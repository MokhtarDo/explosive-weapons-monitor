"""تصحيحات 27 ديسمبر: الرياض مرة واحدة، قرماتورسك «two killed» بالحروف، وتعز مرة واحدة."""
import os
import sqlite3

ROOT = os.path.dirname(os.path.abspath(__file__))
conn = sqlite3.connect(os.path.join(ROOT, "data", "incidents.db"))

conn.execute(
    "UPDATE incidents SET verify_status='removed', verify_note=coalesce(verify_note,'') || ? WHERE id=?",
    (" | نفس واقعة الرياض المحسوبة في #737 (26 ديسمبر) — مش واقعة تانية", 794))

conn.execute(
    "UPDATE incidents SET killed=2, verify_note=coalesce(verify_note,'') || ? WHERE id=?",
    (" | قتلى 2 من نص المصدر two killed (رقم مكتوب بالحروف)", 809))

conn.execute(
    "UPDATE incidents SET verify_status='removed', verify_note=coalesce(verify_note,'') || ? WHERE id=?",
    (" | مكرر: نفس ضربة تعز المحسوبة في #758 (7 قتلى و60 مصابا)", 766))

conn.commit()
print("بالسنة:", tuple(conn.execute(
    "SELECT count(*), coalesce(sum(killed),0), coalesce(sum(injured),0), "
    "count(distinct case when country_code<>'' then country_code end) FROM incidents "
    "WHERE substr(date,1,4)='2026' AND verify_status IN ('verified','corrected','source_blocked')"
).fetchone()))
for r in conn.execute(
        "SELECT date,count(*),coalesce(sum(killed),0),coalesce(sum(injured),0),"
        "count(distinct case when country_code<>'' then country_code end) FROM incidents "
        "WHERE date>='2026-12-25' AND verify_status IN ('verified','corrected','source_blocked') "
        "GROUP BY date ORDER BY date"):
    print("  ", tuple(r))
