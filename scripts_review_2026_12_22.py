"""تطبيق قرارات مراجعة 22 ديسمبر على الصفوف اللي محتاجة تدخّل يدوي (بدليل من نص المصدر)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import store.db  # noqa: E402

ROOT = os.path.dirname(os.path.abspath(__file__))
conn = store.db.connect(os.path.join(ROOT, "data", "incidents.db"))


def set_row(rid, **fields):
    if not fields:
        return
    cols = ", ".join(f"{k}=?" for k in fields)
    conn.execute(f"UPDATE incidents SET {cols} WHERE id=?", (*fields.values(), rid))


def note(rid, text):
    row = conn.execute("SELECT verify_note FROM incidents WHERE id=?", (rid,)).fetchone()
    old = (row["verify_note"] or "") if row else ""
    set_row(rid, verify_note=(old + " | " + text)[:400] if old else text)


# 1) واقعة نيالا: ضربة مسيّرة واحدة على سوق وملعب، 19 ديسمبر، 43 قتيل (MSF عبر راديو تمازج، والجزيرة)
set_row(317, date="2026-12-19", killed=43, injured=None, verify_status="corrected",
        verify_note="الجزيرة (نشر 20 ديسمبر) نقلًا عن MSF: 43 قتيلًا على الأقل بينهم 10 أطفال، "
                    "والهجوم السبت 19 ديسمبر؛ راديو تمازج: أكثر من 150 مصابًا (رقم «أكثر من» مش بيتحول لرقم)")
for dup, why in ((306, "تقرير أولي بـ13 قتيل لنفس الضربة"),
                 (418, "نفس الضربة (43 قتيل) بتاريخ نشر 21 ديسمبر"),
                 (422, "نفس الضربة — MSF: 43 قتيلًا والهجوم 19 ديسمبر")):
    set_row(dup, verify_status="removed")
    note(dup, f"مكرر: نفس واقعة نيالا #317 — {why}")

# 2) سلوفيانسك في دونيتسك أوكرانية، مش روسيا
set_row(543, country="أوكرانيا", country_code="UA", verify_status="verified",
        verify_note="المكان سلوفيانسك في إقليم دونيتسك الأوكراني؛ الدولة اتصلحت من روسيا لأوكرانيا")

# 3) غزة: «Two people were killed» = 2 (رقم مكتوب بالحروف في نص المصدر)
set_row(320, killed=2, verify_status="corrected",
        verify_note="نص المصدر: Two people have been killed … south of Deir al-Balah — الرقم 2 من نص المصدر")

# 4) 319 نفس واقعة 318 (تقدم دبابات لدير البلح) من نفس الموقع
set_row(319, verify_status="removed")
note(319, "مكرر: نفس واقعة #318 (تقدم دبابات جنوب شرق دير البلح) من نفس الموقع")

# 5) حالات المكان اللي اتأكدت بعد إضافة الأسماء اللاتينية
for rid in (221, 325, 326, 431, 532, 318):
    set_row(rid, verify_status="verified")
    note(rid, "اتأكدت بعد مطابقة اسم المكان اللاتيني في نص المصدر")

conn.commit()

print("year:", [tuple(x) for x in conn.execute(
    "SELECT count(*), sum(killed), sum(injured) FROM incidents WHERE date LIKE '2026-%' "
    "AND verify_status IN ('verified','corrected')")])
print("by day:", [tuple(x) for x in conn.execute(
    "SELECT date, count(*), coalesce(sum(killed),0), coalesce(sum(injured),0) FROM incidents "
    "WHERE date >= '2026-12-18' AND verify_status IN ('verified','corrected') GROUP BY date ORDER BY date")])
print("status:", [tuple(x) for x in conn.execute(
    "SELECT verify_status, count(*) FROM incidents GROUP BY verify_status")])
