"""تصحيح 1 يناير 2027: حصيلتا غزة اليومية وملخص فترة روسيا مش وقائع — بتتشال من العدّ."""
import os
import sqlite3

ROOT = os.path.dirname(os.path.abspath(__file__))
conn = sqlite3.connect(os.path.join(ROOT, "data", "incidents.db"))


def drop(rid, note):
    conn.execute("UPDATE incidents SET verify_status='removed', killed=NULL, injured=NULL, "
                 "verify_note=coalesce(verify_note,'') || ? WHERE id=?", (" | " + note, rid))


drop(996, "حصيلة يوم غير مقسمة (19 شهيدا منذ الفجر) — مش واقعة واحدة، اتشالت من العدّ")
drop(995, "حصيلة يوم غير مقسمة (15 شهيدا مع مطلع 2027) — مش واقعة واحدة، اتشالت من العدّ")
drop(1003, "ملخص فترة (4,681 غارة و6 قتلى مدنيين) — مش واقعة، مش مسجل كصف")

conn.commit()
print("اليوم:", tuple(conn.execute(
    "SELECT count(*), coalesce(sum(killed),0), coalesce(sum(injured),0), "
    "count(distinct case when country_code<>'' then country_code end) FROM incidents "
    "WHERE date='2027-01-01' AND verify_status IN ('verified','corrected','source_blocked')").fetchone()))
print("السنة:", tuple(conn.execute(
    "SELECT count(*), coalesce(sum(killed),0), coalesce(sum(injured),0) FROM incidents "
    "WHERE substr(date,1,4)='2027' AND verify_status IN ('verified','corrected','source_blocked')").fetchone()))
