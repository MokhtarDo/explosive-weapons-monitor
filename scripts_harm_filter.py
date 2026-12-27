"""الضرر الفعلي بس: الصف يتعدّ لو المصدر بيقول قتلى/مصابين/تدمير."""
import os
import sqlite3
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
from extract.verify_incident import _has_harm  # noqa: E402

APPLY = "--apply" in sys.argv
conn = sqlite3.connect(os.path.join(ROOT, "data", "incidents.db"))
conn.row_factory = sqlite3.Row


def totals():
    return tuple(conn.execute(
        "SELECT count(*), coalesce(sum(killed),0), coalesce(sum(injured),0), "
        "count(distinct case when country_code<>'' then country_code end) FROM incidents "
        "WHERE substr(date,1,4)='2026' AND verify_status IN ('verified','corrected','source_blocked')"
    ).fetchone())


before = totals()
rows = [dict(r) for r in conn.execute(
    "SELECT id, date, country, location, killed, injured, impact, title, description, verify_status FROM incidents "
    "WHERE verify_status IN ('verified','corrected','source_blocked') ORDER BY date, id").fetchall()]

drop = [r for r in rows if not _has_harm(r)]
by_day = {}
for r in drop:
    by_day[r["date"]] = by_day.get(r["date"], 0) + 1
    if APPLY:
        conn.execute(
            "UPDATE incidents SET verify_status='no_harm', verify_note=coalesce(verify_note,'') || ? "
            "WHERE id=?",
            (" | المصدر مش بيذكر ضرر فعلي (تصريح/إعلان/اعتراض) — مش واقعة", r["id"]))
if APPLY:
    conn.commit()

print("هيتشال من العدّ: %s صف من %s (apply=%s)" % (len(drop), len(rows), APPLY))
print("بالأيام:", dict(sorted(by_day.items())))
for r in drop[:20]:
    print("  #%s %s | %s | %s" % (r["id"], r["date"], r["country"], (r["title"] or "")[:60]))
print("السنة قبل:", before)
if APPLY:
    print("السنة بعد:", totals())
