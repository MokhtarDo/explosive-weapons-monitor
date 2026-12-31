"""تصحيحات مراجعة 31 ديسمبر: حصائل فترة، مكررين، رقم مجمّع، وقتيلان ناقصان، وخبر إثيوبيا المكرر."""
import os
import sqlite3

ROOT = os.path.dirname(os.path.abspath(__file__))
conn = sqlite3.connect(os.path.join(ROOT, "data", "incidents.db"))


def upd(rid, **fields):
    sets = ", ".join(k + "=?" for k in fields)
    conn.execute("UPDATE incidents SET " + sets + " WHERE id=?", (*fields.values(), rid))


def note(rid, text):
    conn.execute("UPDATE incidents SET verify_note=coalesce(verify_note,'') || ? WHERE id=?", (" | " + text, rid))


# 1) حصائل فترة: تفضل وقائع موثقة بدون أرقام
upd(895, killed=None, injured=None)
note(895, "حصيلة أسبوع بتعز (20 قتيلا و120 مصابا خلال 7 أيام) — مش واقعة واحدة، الأرقام متشالة")
upd(904, killed=None, injured=None)
note(904, "حصيلة أسبوع بتعز (27 قتيلا في 568 انتهاكا) — مش واقعة واحدة، الأرقام متشالة")
upd(131, killed=None, injured=None)
note(131, "حصيلة 24 ساعة (97 غارة) — مش واقعة واحدة، بدون أرقام ضحايا")

# 2) المكررين
upd(886, verify_status="removed")
note(886, "مكرر #122 — نفس مقال middle-east-online بالعربي والإنجليزي، الـ34 قتيل محسوبين في #122")
upd(40, verify_status="removed")
note(40, "مكرر #39 — نفس ضربة سوق تعز/الوازعية والـ30 قتيل محسوبين في #39 (الدولة كانت غير محدد فما اتمسكش)")

# 3) رقم مجمّع مش مقسوم
upd(920, killed=None, injured=None)
note(920, "المصدر: مقتل وجرح 30 مدنيا — رقم مجمّع (قتلى+جرحى) مش مقسوم، مش محسوب")

# 4) وقتيلان ناقصان في تعز
upd(933, killed=2)
note(933, "المصدر: مقتل شخصين وإصابة 60 مدنيا — القتيلان من صيغة المثنى")

# 5) خبر إثيوبيا/السودان: صف واحد وروابط التانيين في نوتته
note(955, "نفس الخبر بروابط تانية: "
          "https://www.alsahwa-yemen.net (نسخة عربية) و Cyprus Mail (نسخة إنجليزية) — اتدمجوا هنا")
upd(961, verify_status="removed")
note(961, "مكرر #955 — نفس خبر القصف السوداني على متيما")
upd(970, verify_status="removed")
note(970, "مكرر #955 — نفس خبر القصف السوداني على متيما (Cyprus Mail)")

conn.commit()
print("السنة:", tuple(conn.execute(
    "SELECT count(*), coalesce(sum(killed),0), coalesce(sum(injured),0), "
    "count(distinct case when country_code<>'' then country_code end) FROM incidents "
    "WHERE substr(date,1,4)='2026' AND verify_status IN ('verified','corrected','source_blocked')"
).fetchone()))
print("ديسمبر كامل:", tuple(conn.execute(
    "SELECT count(*), coalesce(sum(killed),0), coalesce(sum(injured),0) FROM incidents "
    "WHERE substr(date,1,7)='2026-12' AND verify_status IN ('verified','corrected','source_blocked')"
).fetchone()))
print("ديسمبر 19-31:", tuple(conn.execute(
    "SELECT count(*), coalesce(sum(killed),0), coalesce(sum(injured),0) FROM incidents "
    "WHERE date>='2026-12-19' AND substr(date,1,7)='2026-12' AND verify_status IN ('verified','corrected','source_blocked')"
).fetchone()))
print("ديسمبر 19-31 عربي:", tuple(conn.execute(
    "SELECT count(*), coalesce(sum(killed),0), coalesce(sum(injured),0) FROM incidents "
    "WHERE date>='2026-12-19' AND substr(date,1,7)='2026-12' AND verify_status IN ('verified','corrected','source_blocked') "
    "AND country_code IN ('PS','YE','SD','SY','LB','IQ','SA','EG','JO','KW','AE','QA','BH','OM','LY','TN','DZ','MA','MR','SO','DJ','KM')"
).fetchone()))
