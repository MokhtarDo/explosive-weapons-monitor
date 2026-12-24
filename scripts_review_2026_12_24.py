"""تنضيف 24 ديسمبر: بيان مش واقعة، دمج انفجار المزة، وتصحيح دولة الدمازين."""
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


# 1) تصريح جوتيريش عن الأزمة الإنسانية = مش واقعة سلاح متفجر
upd(671, verify_status="removed")
note(671, "بيان/تصريح عن الأزمة الإنسانية مش واقعة سلاح متفجر — اتشال")

# 2) فيديو فيسبوك عن ضربة أفغانية على باكستان: الرقم 12 مش مؤكد إنه للواقعة دي
upd(684, killed=None, verify_status="needs_review")
note(684, "المصدر فيديو فيسبوك والعنوان عن ضربة أفغانية على باكستان؛ رقم 12 قتيل مش مؤكد للواقعة دي — محتاج مصدر مكتوب")

# 3) انفجار سيارة بحي المزة بدمشق: صفّين لنفس الواقعة (3 قتلى و7 مصابين)
upd(670, killed=3, injured=7, verify_status="corrected")
note(670, "نفس واقعة انفجار المزة: 3 قتلى و7 مصابين (العربية/فرانس24)")
upd(666, verify_status="removed")
note(666, "مكرر: نفس واقعة انفجار السيارة بحي المزة #670")

# 4) الدمازين في ولاية النيل الأزرق السودانية
upd(672, country="السودان", country_code="SD", verify_status="verified")
note(672, "الدمازين في ولاية النيل الأزرق السودانية — الدولة اتحددت من اسم المكان")

conn.commit()
print("today:", [tuple(x) for x in conn.execute(
    "SELECT id,country,location,killed,injured,verify_status FROM incidents WHERE date='2026-12-24' AND verify_status IN ('verified','corrected')")])
print("day:", [tuple(x) for x in conn.execute(
    "SELECT count(*), coalesce(sum(killed),0), coalesce(sum(injured),0), count(DISTINCT country_code) FROM incidents "
    "WHERE date='2026-12-24' AND verify_status IN ('verified','corrected')")])
print("year:", [tuple(x) for x in conn.execute(
    "SELECT count(*), sum(killed), sum(injured) FROM incidents WHERE date LIKE '2026-%' AND verify_status IN ('verified','corrected')")])
