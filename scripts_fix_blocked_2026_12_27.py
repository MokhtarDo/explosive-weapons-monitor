"""تصحيحات الصفوف اللي كانت محجوبة (403) واتحسبت — بأدلة من ملخص المصدر نفسه."""
import os
import sqlite3

ROOT = os.path.dirname(os.path.abspath(__file__))
conn = sqlite3.connect(os.path.join(ROOT, "data", "incidents.db"))


def upd(rid, **fields):
    sets = ", ".join(k + "=?" for k in fields)
    conn.execute("UPDATE incidents SET " + sets + " WHERE id=?", (*fields.values(), rid))


upd(682, killed=None, verify_status="needs_review",
    verify_note="المصدر محجوب (403). الدولة/المكان في البطاقة (لبنان/صور) مش مطابقين للخبر "
                "(سوريا/الغوطة الشرقية) واحتمال إعادة نشر — مش محسوب")

upd(740, killed=2, injured=24,
    verify_note="المصدر محجوب (403). الملخص: قتلت امرأتان وأصيب 24 شخصا — اتصلّح من 14/60؛ "
                "الـ14 إشارة لتاريخ أقدم (مطار الرياض) والـ60 من فقرة تعز")

upd(775, killed=2, injured=24,
    verify_note="المصدر محجوب (403). نفس واقعة الرياض: امرأتان و24 مصابا؛ الـ60 كانت من فقرة تعز")

upd(769, killed=None, injured=None, verify_status="needs_review",
    verify_note="11 قتيلا/18 مصابا خلال 24 ساعة — حصيلة فترة مش واقعة واحدة، مش محسوبة")

conn.commit()
print("الحالة الآن:")
for r in conn.execute("SELECT verify_status, count(*) FROM incidents GROUP BY 1"):
    print("  ", r)
print("السنة:", tuple(conn.execute(
    "SELECT count(*), coalesce(sum(killed),0), coalesce(sum(injured),0), "
    "count(distinct case when country_code<>'' then country_code end) FROM incidents "
    "WHERE substr(date,1,4)='2026' AND verify_status IN ('verified','corrected','source_blocked')"
).fetchone()))

# 775/825: نفس واقعة الرياض يوم السبت 26 ديسمبر (المصدر بيقول «السبت») — تاريخ الواقعة 26 مش 27
for rid in (775, 825):
    conn.execute("UPDATE incidents SET date='2026-12-26', verify_note=coalesce(verify_note,'') || ? "
                 "WHERE id=?", (" | الواقعة يوم السبت 26 ديسمبر حسب المصدر", rid))
conn.commit()
print("بعد تصحيح تاريخ الرياض:", tuple(conn.execute(
    "SELECT count(*), coalesce(sum(killed),0), coalesce(sum(injured),0) FROM incidents "
    "WHERE date='2026-12-26' AND verify_status IN ('verified','corrected','source_blocked')").fetchone()))
