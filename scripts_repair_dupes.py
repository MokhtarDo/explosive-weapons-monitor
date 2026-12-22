"""تنضيف الصفوف المكررة: نفس اللينك اتسجل مرتين (هاش قديم مش متحدّث بعد تحويل لينك جوجل)."""
import sqlite3, sys
sys.path.insert(0, '.')
from extract.dedupe import url_hash

RANK = {'verified': 0, 'corrected': 1, 'needs_review': 2, 'removed': 3}
DB = 'data/incidents.db'
c = sqlite3.connect(DB)
c.row_factory = sqlite3.Row
rows = c.execute("select id,date,country,country_code,location,killed,url,url_hash,verify_status from incidents order by id").fetchall()

groups = {}
for r in rows:
    groups.setdefault(url_hash(r['url']), []).append(r)

marked = []
for h, g in groups.items():
    if len(g) < 2:
        continue
    g = sorted(g, key=lambda r: (RANK.get(r['verify_status'], 9), r['id']))
    keep = g[0]
    for other in g[1:]:
        note = "مكرر: نفس اللينك متسجل في صف تاني (#%s)" % keep['id']
        c.execute("update incidents set verify_status='removed', verify_note=coalesce(verify_note,'') || ' | ' || ? where id=?", (note, other['id']))
        c.execute("update incidents set url_hash=? where id=?", ("%s#dup%d" % (h, other['id']), other['id']))
        marked.append((other['id'], keep['id'], other['verify_status']))
    c.execute("update incidents set url_hash=? where id=?", (h, keep['id']))

c.commit()
print("اتشالوا كمكرر لينك:", len(marked))
for m in marked:
    print("  ", m)
print("status counts:", [tuple(x) for x in c.execute("select verify_status,count(*) from incidents group by verify_status")])
print("year verified:", [tuple(x) for x in c.execute("select count(*),sum(killed),sum(injured),count(distinct country) from incidents where date like '2026-%' and verify_status in ('verified','corrected')")])
