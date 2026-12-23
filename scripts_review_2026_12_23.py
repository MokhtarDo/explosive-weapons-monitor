"""تنضيف تكرارات 23 ديسمبر: ناقلات البصرة، الضربة الباكستانية على أفغانستان، وحصيلة تعز التراكمية."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import store.db  # noqa: E402

ROOT = os.path.dirname(os.path.abspath(__file__))
conn = store.db.connect(os.path.join(ROOT, "data", "incidents.db"))


def upd(rid, **fields):
    cols = ", ".join(f"{k}=?" for k in fields)
    conn.execute(f"UPDATE incidents SET {cols} WHERE id=?", (*fields.values(), rid))


def note(rid, text):
    row = conn.execute("SELECT verify_note FROM incidents WHERE id=?", (rid,)).fetchone()
    old = (row["verify_note"] or "") if row else ""
    upd(rid, verify_note=(old + " | " + text)[:400] if old else text)


# 1) ناقلتا النفط قبالة ميناء البصرة = واقعة واحدة (532 أول تقرير 22 ديسمبر)
for dup in (642, 664):
    upd(dup, verify_status="removed")
    note(dup, "مكرر: نفس واقعة استهداف ناقلتي النفط قبالة البصرة #532")

# 2) الضربة الباكستانية على أفغانستان = واقعة واحدة (#639 أكمل الأرقام: 12 قتيلًا و20 مصابًا)
for dup in (660, 661):
    upd(dup, verify_status="removed")
    note(dup, "مكرر: نفس الضربة الباكستانية على أفغانستان #639 (المصادر اختلفت: 12 و8 قتلى)")
note(639, "مصادر تانية قالت 8 قتلى (أوناما) و12 (سكاي/أورجانيزر) — السجل محتفظ برقم سكاي مع ذكر الاختلاف")

# 3) تعز: الخبر عن «تحييد 649 حوثيًا» = حصيلة عملية تراكمية، مش واقعة واحدة
upd(640, verify_status="removed")
note(640, "حصيلة تراكمية للجيش اليمني (649 حوثيًا) مش واقعة واحدة — اتشال")

# 4) تعز: «مقتل وإصابة 14 مدنيًا» رقم واحد مجمّع، مش 14 مصابًا
upd(654, killed=None, injured=None,
    verify_note="المصدر جمع القتلى والمصابين في رقم واحد (14) — مش مقسوم، فمفيش رقمين منفصلين")

conn.commit()
print("by day:", [tuple(x) for x in conn.execute(
    "SELECT date, count(*), coalesce(sum(killed),0), coalesce(sum(injured),0) FROM incidents "
    "WHERE date >= '2026-12-22' AND verify_status IN ('verified','corrected') GROUP BY date ORDER BY date")])
print("year:", [tuple(x) for x in conn.execute(
    "SELECT count(*), sum(killed), sum(injured), count(DISTINCT country_code) FROM incidents "
    "WHERE date LIKE '2026-%' AND verify_status IN ('verified','corrected')")])
