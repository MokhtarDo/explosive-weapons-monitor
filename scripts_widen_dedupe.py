"""توسيع قاعدة التكرار: نفس اليوم + نفس المكان + أرقام متوافقة (ناقصة/كاملة) = واقعة واحدة.

بنحتفظ بالصف الأكمل أرقامًا، وبنكمّل الفراغات من الصفوف التانية، وبنشيل الباقي
بنوتة فيها أرقامه. التشغيل: python3 scripts_widen_dedupe.py [--apply] [--since YYYY-MM-DD]
"""
import os
import sqlite3
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
from extract.dedupe import is_duplicate  # noqa: E402

APPLY = "--apply" in sys.argv
SINCE = ""
if "--since" in sys.argv:
    SINCE = sys.argv[sys.argv.index("--since") + 1]

RANK = {"verified": 0, "corrected": 1, "source_blocked": 2, "needs_review": 3, "removed": 4}
COUNTING = ("verified", "corrected", "source_blocked")

conn = sqlite3.connect(os.path.join(ROOT, "data", "incidents.db"))
conn.row_factory = sqlite3.Row


def totals():
    r = conn.execute(
        "SELECT count(*), coalesce(sum(killed),0), coalesce(sum(injured),0), "
        "count(distinct case when country_code<>'' then country_code end) FROM incidents "
        "WHERE substr(date,1,4)='2026' AND verify_status IN ('verified','corrected','source_blocked')"
    ).fetchone()
    return tuple(r)


sql = ("SELECT id, date, country, country_code, location, killed, injured, title, url, "
       "verify_status, verify_note FROM incidents WHERE verify_status IN ('verified','corrected',"
       "'source_blocked') AND location NOT IN ('', 'غير محدد') ")
params = ()
if SINCE:
    sql += "AND date >= ? "
    params = (SINCE,)
rows = [dict(r) for r in conn.execute(sql + "ORDER BY id", params).fetchall()]

groups = {}
for r in rows:
    groups.setdefault((r["date"], r["country_code"], r["location"]), []).append(r)

before = totals()
merges, per_day = [], {}
for key, items in groups.items():
    if len(items) < 2:
        continue
    # الكيبير لازم يكون صف محسوب لو فيه واحد، وبعده الأكمل أرقامًا، وبعده الأقدم
    items.sort(key=lambda r: (0 if r["verify_status"] in COUNTING else 1,
                              -(int(r["killed"] is not None) + int(r["injured"] is not None)),
                              RANK.get(r["verify_status"], 9), r["id"]))
    clusters = []
    for r in items:
        placed = False
        for cl in clusters:
            if is_duplicate(r, cl[0]):
                cl.append(r)
                placed = True
                break
        if not placed:
            clusters.append([r])
    for cl in clusters:
        if len(cl) < 2:
            continue
        keep, rest = cl[0], cl[1:]
        for other in rest:
            gained = []
            for field, label in (("killed", "قتلى"), ("injured", "مصابين")):
                if keep[field] is None and other[field] is not None:
                    keep[field] = other[field]
                    gained.append(f"{label} {other[field]}")
            note = "مكرر: نفس اليوم والمكان — اتدمج في #%s" % keep["id"]
            if gained:
                note += " وأرقامه اتضافت (" + "، ".join(gained) + ")"
            merges.append((other["id"], keep["id"], key, other["verify_status"], note))
            per_day[key[0]] = per_day.get(key[0], 0) + 1
            if APPLY:
                conn.execute(
                    "UPDATE incidents SET verify_status='removed', verify_note=coalesce(verify_note,'')"
                    " || ' | ' || ? WHERE id=?", (note[:300], other["id"]))
        if APPLY:
            conn.execute("UPDATE incidents SET killed=?, injured=? WHERE id=?",
                         (keep["killed"], keep["injured"], keep["id"]))

if APPLY:
    conn.commit()

print(f"مدموج: {len(merges)}  (apply={APPLY} since={SINCE or 'الكل'})")
print("باليوم:", dict(sorted(per_day.items())))
for m in merges[:25]:
    print("  #%s -> #%s | %s | %s | %s" % (m[0], m[1], m[2][0], m[2][2], m[4]))
print("السنة قبل:", before)
if APPLY:
    print("السنة بعد:", totals())
