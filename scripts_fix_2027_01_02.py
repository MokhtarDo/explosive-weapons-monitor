"""تصحيح 2 يناير 2027: مقال مش واقعة + خبر مقتل مكرر تلات مرات."""
import os
import sqlite3

ROOT = os.path.dirname(os.path.abspath(__file__))
conn = sqlite3.connect(os.path.join(ROOT, "data", "incidents.db"))


def drop(rid, note):
    conn.execute("UPDATE incidents SET verify_status='removed', verify_note=coalesce(verify_note,'') || ? "
                 "WHERE id=?", (" | " + note, rid))


drop(1009, "مش واقعة — مقال علمي عن النمل، اتشال من العدّ")
drop(1013, "مكرر #1017 — نفس خبر مقتل مجتبى خامنئي في غارة على مشهد (نفي/ترجيح مش واقعة مستقلة)")
drop(1021, "مكرر #1017 — نفس خبر مقتل مجتبى خامنئي في غارة على مشهد (تقديرات إسرائيلية)")
conn.execute("UPDATE incidents SET verify_note=coalesce(verify_note,'') || ? WHERE id=?",
             (" | الخبر منسوب لمصادر إسرائيلية — مقتل في غارة جوية على مشهد", 1017))
conn.commit()
print("اليوم:", tuple(conn.execute(
    "SELECT count(*), coalesce(sum(killed),0), coalesce(sum(injured),0), "
    "count(distinct case when country_code<>'' then country_code end) FROM incidents "
    "WHERE date='2027-01-02' AND verify_status IN ('verified','corrected','source_blocked')").fetchone()))
print("السنة:", tuple(conn.execute(
    "SELECT count(*), coalesce(sum(killed),0), coalesce(sum(injured),0) FROM incidents "
    "WHERE substr(date,1,4)='2027' AND verify_status IN ('verified','corrected','source_blocked')").fetchone()))
