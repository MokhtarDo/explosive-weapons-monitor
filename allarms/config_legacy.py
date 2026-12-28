"""إعدادات المشروع: المسارات، المتغيرات، فئات التصنيف، ومصادر الأخبار (RSS).

كل حاجة قابلة للتعديل هنا من غير ما تلمس باقي الكود.
"""

from __future__ import annotations

import os
from pathlib import Path

# ---------- المسارات ----------
BASE_DIR = Path(__file__).resolve().parent.parent
MEMORY_DIR = BASE_DIR / "allarms" / "memory"
REPORTS_DIR = BASE_DIR / "reports"      # تقرير منفصل لكل يوم (docx + pdf)
DATA_DIR = BASE_DIR / "data" / "allarms"   # السجل التراكمي (csv + xlsx)
DAILY_DIR = DATA_DIR / "daily"          # ملف CSV منفصل لكل يوم
PROFILE_PATH = MEMORY_DIR / "profile.md"
NOTES_PATH = MEMORY_DIR / "notes.md"
RULES_PATH = BASE_DIR / "rules.md"
INCIDENTS_CSV = DATA_DIR / "incidents.csv"
INCIDENTS_XLSX = DATA_DIR / "incidents.xlsx"
ENV_PATH = BASE_DIR / ".env"

# أقصى طول لرسالة تليجرام واحدة (تليجرام بيسمح بـ 4096، سايبين هامش)
MAX_MESSAGE_CHARS = 3500


class ConfigError(Exception):
    """خطأ في الإعدادات، برسالة عربية واضحة للمستخدم."""


def load_dotenv(path: Path = ENV_PATH) -> None:
    """يقرأ ملف .env ويحمّل قيمه في متغيرات البيئة.

    مكتوب هنا باليد عشان المشروع ما يحتاجش مكتبة زيادة.
    القيم الموجودة بالفعل في البيئة (زي GitHub Actions) مش بتتغير.
    """
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


# مفيش تحميل .env هنا: القيم بتيجي من بيئة التشغيل (GitHub Actions secrets)


def require_env(name: str, hint: str = "") -> str:
    """يرجّع قيمة متغير بيئة أو يرفع خطأ واضح بالعربي لو مش موجود."""
    value = os.getenv(name, "").strip()
    if not value:
        msg = f"المتغير {name} مش موجود. ضيفه في ملف .env (شوف .env.example)."
        if hint:
            msg += f"\n{hint}"
        raise ConfigError(msg)
    return value


def gemini_api_key() -> str:
    return require_env(
        "GEMINI_API_KEY",
        "هات المفتاح من https://aistudio.google.com/apikey",
    )


def telegram_token() -> str:
    return require_env(
        "TELEGRAM_BOT_TOKEN",
        "هات التوكن من BotFather على تليجرام (/newbot).",
    )


def telegram_chat_id() -> str:
    return require_env(
        "TELEGRAM_CHAT_ID",
        "ده الـ chat id بتاعك. افتح البوت وابعتله /start وبعدها شوف الرقم من @userinfobot.",
    )


def allowed_user_id() -> int | None:
    """لو محدد، البوت بيرد على صاحب الحساب ده بس."""
    raw = os.getenv("ALLOWED_USER_ID", "").strip()
    return int(raw) if raw.isdigit() else None


def model_name() -> str:
    return os.getenv("GEMINI_MODEL", "").strip() or "gemini-helium"


# ---------- فئات التصنيف الخمسة ----------
# دي القيم المسموح بيها في عمود category في السجل.
CATEGORY_EXPLOSIVE = "أسلحة متفجرة"
CATEGORY_SMALL_ARMS = "أسلحة صغيرة"
CATEGORY_TRAFFICKING = "ضبط وتهريب"
CATEGORY_TRADE = "تجارة أسلحة"
CATEGORY_REMNANTS = "مخلفات حرب"

CATEGORIES = (
    CATEGORY_EXPLOSIVE,
    CATEGORY_SMALL_ARMS,
    CATEGORY_TRAFFICKING,
    CATEGORY_TRADE,
    CATEGORY_REMNANTS,
)

# القيمة اللي بنكتبها في أي خانة ناقصة. ممنوع التخمين.
UNKNOWN = "غير مسجل"

# ---------- أعمدة ملف incidents.csv ----------
# الأعمدة من 2 لـ 20 هي المخطط اللي محمد طلبه بالحرف (نفس منطق
# Explosive Weapons Monitor / Insecurity Insight). الأعمدة الإدارية
# (id / category / description / date_collected / notes) زايدة عشان
# إدارة السجل والحصر اليومي، ومش بتغيّر ترتيب الأعمدة المطلوبة.
CSV_COLUMNS = [
    "id",                  # رقم الصف: INC-0001
    "incident_date",       # 1. تاريخ الحادث
    "country",             # 2. موقع الحادث: الدولة
    "place",               # 2. موقع الحادث: المدينة/المكان
    "weapon_type",         # 3. نوع السلاح المستخدم
    "party",               # 4. الجهة التي يُشار إلى أنها استخدمته
    "target",              # 5. الهدف المستهدف
    "detonation_method",   # 6. طريقة التفجير
    "health_impact",       # 7. الأثر على الصحة
    "education_impact",    # 8. الأثر على التعليم
    "aid_impact",          # 9. الأثر على المساعدات
    "access_impact",       # 10. أثر على الوصول
    "case_type",           # 11. نوع الحالة
    "killed",              # 12. القتلى (إجمالي)
    "injured",             # 12. المصابين (إجمالي)
    "civilian_killed",     # 12. منهم مدنيون: قتلى
    "civilian_injured",    # 12. منهم مدنيون: مصابون
    "source_name",         # 13. اسم المصدر
    "source_url",          # 13. لينك المصدر
    "verification",        # 14. حالة التحقق
    "category",            # إداري: واحد من الفئات الخمسة (للحصر اليومي)
    "description",         # إداري: وصف الحادثة في سطر
    "date_collected",      # إداري: تاريخ الجمع
    "notes",               # إداري: ملاحظات
]

# ---------- نوع الحالة (عمود case_type) ----------
CASE_EXPLOSION = "انفجار"
CASE_UNEXPLODED = "لم ينفجر"
CASE_UXO = "مخلفات قديمة (UXO)"
CASE_ACCESS = "عرقلة وصول"
CASE_TYPES = (CASE_EXPLOSION, CASE_UNEXPLODED, CASE_UXO, CASE_ACCESS)

# ---------- حالة التحقق (عمود verification) ----------
VERIFIED = "موثق"           # مصدرين مستقلين على الأقل، أو بيان رسمي
NEEDS_REVIEW = "يحتاج مراجعة"  # مصدر واحد أو تفاصيل ناقصة

# ---------- المصادر ----------
# كل المصادر دي اتجربت وشغالة (RSS). تقدر تضيف أو تشيل براحتك.
FEEDS = [
    # وكالات وصحف عالمية
    {"name": "Al Jazeera English", "url": "https://www.aljazeera.com/xml/rss/all.xml", "lang": "en"},
    {"name": "BBC World", "url": "https://feeds.bbci.co.uk/news/world/rss.xml", "lang": "en"},
    {"name": "The Guardian World", "url": "https://www.theguardian.com/world/rss", "lang": "en"},
    {"name": "DW World", "url": "https://rss.dw.com/rdf/rss-en-world", "lang": "en"},
    {"name": "Middle East Eye", "url": "https://www.middleeasteye.net/rss", "lang": "en"},
    # منظمات توثيق
    {"name": "AOAV", "url": "https://aoav.org.uk/feed/", "lang": "en"},
    {"name": "Airwars", "url": "https://airwars.org/feed/", "lang": "en"},
    {"name": "bellingcat", "url": "https://www.bellingcat.com/feed/", "lang": "en"},
    {"name": "UN News", "url": "https://news.un.org/feed/subscribe/en/news/all/rss.xml", "lang": "en"},
    {"name": "ReliefWeb", "url": "https://reliefweb.int/updates/rss.xml", "lang": "en"},
    {"name": "Defense One", "url": "https://www.defenseone.com/rss/all/", "lang": "en"},
    # مصادر عربية
    {"name": "الجزيرة نت", "url": "https://www.aljazeera.net/rss", "lang": "ar"},
    {"name": "BBC عربي", "url": "https://feeds.bbci.co.uk/arabic/rss.xml", "lang": "ar"},
    {"name": "أخبار الأمم المتحدة", "url": "https://news.un.org/feed/subscribe/ar/news/all/rss.xml", "lang": "ar"},
    {"name": "DW عربية", "url": "https://rss.dw.com/rdf/rss-ar-all", "lang": "ar"},
    {"name": "ReliefWeb عربي", "url": "https://reliefweb.int/updates/rss.xml?language=ar", "lang": "ar"},
]

# ---------- توقيت التشغيل اليومي ----------
# محمد عايز الجمع يحصل آخر اليوم بتوقيت القاهرة، والحصر يتبعت بعده على طول.
DIGEST_TIME_LOCAL = "23:30"  # بتوقيت القاهرة (Africa/Cairo)
# كرون GitHub Actions بيتكتب بـ UTC: القاهرة = +2 شتاء و +3 صيف.
# 23:30 القاهرة = 21:30 UTC في الشتاء، و= 20:30 UTC في الصيف.
CRON_UTC = "30 21 * * *"

# أقصى عدد أخبار بتتبعت للموديل في دورة جمع واحدة (توفيرًا للحد المجاني).
MAX_CANDIDATES = 12


# ======================================================================
# وحدة صفقات الأسلحة (deals) — سجل مستقل عن سجل حوادث الأسلحة المتفجرة.
# ======================================================================

DEALS_CSV = DATA_DIR / "deals.csv"       # السجل التراكمي للصفقات
DEALS_XLSX = DATA_DIR / "deals.xlsx"
DEALS_DAILY_SUFFIX = "_deals"            # data/daily/YYYY-MM-DD_deals.csv

# ---------- أعمدة ملف deals.csv ----------
DEALS_CSV_COLUMNS = [
    "id",                 # رقم الصف: DL-0001
    "deal_date",          # تاريخ الإعلان/الصفقة
    "seller",             # البائع (دولة/شركة)
    "buyer",              # المشتري (دولة/جماعة/تيار/شركة)
    "buyer_type",         # نوع المشتري
    "weapon_system",      # نوع السلاح/المنظومة
    "quantity",           # العدد كما ورد
    "value_amount",       # القيمة بالوحدة الكاملة (رقم) أو «غير مسجل»
    "currency",           # العملة كما وردت (USD/EUR/...)
    "value_as_stated",    # القيمة بالنص زي ما المصدر قالها
    "status",             # الحالة: إخطار/توقيع/تسليم/مناقصة/موافقة تصدير/ضبطية/مفاوضات
    "legality",           # الوضع القانوني: مشروعة / غير مشروعة / غير مسجل
    "legality_reason",    # سبب الوصف القانوني (حظر تسليح، تهريب، تحويل مسار...)
    "evidence_type",      # نوع الدليل
    "note",               # ملاحظة
    "source_name",        # اسم المصدر
    "source_url",         # لينك المصدر
    "verification",       # حالة التحقق (اللينك اتفتح / يحتاج مراجعة)
    "date_collected",     # تاريخ الجمع
    # ---------- التقييم القانوني وفق معاهدة تجارة الأسلحة (ATT) ----------
    "assessment",         # مسؤولة / غير مسؤولة / مشتبه فيها / غير محدد
    "att_basis",          # أساس التقييم: المادة 6 / 7 / 11
    "assessment_reason",  # سبب مختصر للتقييم
    "assessment_source",  # نص المصدر / استنتاج الفريق
    "diversion",          # تحويل وجهة: نعم / لا / غير مسجل
    "diversion_detail",   # تفاصيل التحويل لو موجودة
    "end_user",           # الجهة المستلمة النهائية (اسم)
    "end_user_type",      # دولة / جماعة مسلحة / تيار إرهابي / غير معروف
    # ---------- سلسلة النقل ----------
    "origin",             # المنشأ: بلد/شركة التصنيع
    "intermediary",       # المستلم الوسيط في السلسلة
    "op_type",            # نوع العملية: نقل مباشر/إعادة تصدير/تحويل وجهة/استيلاء/ضبطية
    "chain_id",           # رقم السلسلة: CH-0001
    "chain_key",          # مفتاح السلسلة (نص موحّد بيربط الحلقات)
    "source_type",        # نوع المصدر: وكالة/صحيفة/حكومي/أممي/سوشيال ميديا
    "att_violation",      # المادة المخالفة: م6/م7/م9/م10/م11 أو متوافقة/غير محدد
    "doc_type",           # نوع الوثيقة: عقد نهائي/مذكرة نية/خطاب نوايا/إخطار/إعلان
    "exhibition",         # المعرض: الاسم — المكان — التاريخ
    "record_type",        # نوع السطر: صفقة/عقد أو عرض في معرض
]

# ---------- حالات الصفقة (عمود status) ----------
DEAL_CONGRESS = "إخطار للكونجرس"
DEAL_EXPORT_APPROVAL = "موافقة تصدير"
DEAL_SIGNED = "توقيع عقد"
DEAL_DELIVERY = "تسليم"
DEAL_TENDER = "مناقصة"
DEAL_TALKS = "مفاوضات"
DEAL_SEIZURE = "ضبطية"
DEAL_OTHER = "أخرى"
DEAL_STATUSES = (
    DEAL_CONGRESS,
    DEAL_EXPORT_APPROVAL,
    DEAL_SIGNED,
    DEAL_DELIVERY,
    DEAL_TENDER,
    DEAL_TALKS,
    DEAL_SEIZURE,
    DEAL_OTHER,
)

# ---------- أنواع المشتري ----------
BUYER_STATE = "دولة"
BUYER_ARMED_GROUP = "جماعة مسلحة"
BUYER_TERROR = "تيار/تنظيم إرهابي"
BUYER_COMPANY = "شركة"
BUYER_OTHER = "أخرى"
BUYER_TYPES = (BUYER_STATE, BUYER_ARMED_GROUP, BUYER_TERROR, BUYER_COMPANY, BUYER_OTHER)

# ---------- الوضع القانوني ----------
LEGAL = "مشروعة (معلنة/مرخصة)"
ILLEGAL = "غير مشروعة"
LEGALITY_UNKNOWN = "غير مسجل"
LEGALITY_VALUES = (LEGAL, ILLEGAL, LEGALITY_UNKNOWN)

# ---------- نوع الدليل ----------
EVIDENCE_UN_SC = "قرار مجلس الأمن"
EVIDENCE_UN_POE = "تقرير فريق خبراء أممي"
EVIDENCE_SEIZURE = "ضبطية رسمية"
EVIDENCE_INVESTIGATION = "تحقيق صحفي موثق"
EVIDENCE_GOV = "بيان حكومي"
EVIDENCE_OFFICIAL = "إخطار رسمي (كونجرس/حكومة)"
EVIDENCE_UNKNOWN = "غير مسجل"
EVIDENCE_TYPES = (
    EVIDENCE_UN_SC,
    EVIDENCE_UN_POE,
    EVIDENCE_SEIZURE,
    EVIDENCE_INVESTIGATION,
    EVIDENCE_GOV,
    EVIDENCE_OFFICIAL,
    EVIDENCE_UNKNOWN,
)

# ---------- مصادر الصفقات ----------
# ملاحظة: السجل الرسمي للأمم المتحدة (UN Register of Conventional Arms) سنوي
# مش يومي، فمش مستخدم هنا كتدفق يومي. كل المصادر دي اتجربت وشغالة.
FEDERAL_REGISTER_API = (
    "https://www.federalregister.gov/api/v1/documents.json"
    "?per_page={per_page}&order=newest"
    "&conditions%5Bterm%5D=%22Arms+Sales+Notification%22"
    "&fields%5B%5D=title&fields%5B%5D=publication_date&fields%5B%5D=html_url"
    "&fields%5B%5D=abstract&fields%5B%5D=document_number&fields%5B%5D=raw_text_url"
)

DEAL_FEEDS = [
    {"name": "Defense News", "url": "https://www.defensenews.com/arc/outboundfeeds/rss/", "lang": "en"},
    {"name": "Breaking Defense", "url": "https://breakingdefense.com/feed/", "lang": "en"},
    {"name": "Defense One", "url": "https://www.defenseone.com/rss/all/", "lang": "en"},
    {"name": "Naval News", "url": "https://www.navalnews.com/feed/", "lang": "en"},
    {"name": "Flight Global", "url": "https://www.flightglobal.com/rss", "lang": "en"},
    {"name": "EDR Magazine", "url": "https://www.edrmagazine.eu/feed", "lang": "en"},
    {"name": "Shephard Media", "url": "https://www.shephardmedia.com/news/feed/", "lang": "en"},
    {"name": "Defence Procurement International", "url": "https://www.defenceprocurementinternational.com/rss", "lang": "en"},
    {"name": "TASS", "url": "https://www.tass.com/rss/v2.xml", "lang": "en"},
    # مصادر تحقيق وتهريب (لتجارة الأسلحة غير المشروعة)
    {"name": "bellingcat", "url": "https://www.bellingcat.com/feed/", "lang": "en"},
    {"name": "InSight Crime", "url": "https://insightcrime.org/feed/", "lang": "en"},
    {"name": "ReliefWeb", "url": "https://reliefweb.int/updates/rss.xml", "lang": "en"},
]

# كلمات الفلترة الأولى للصفقات (مش تصنيف — بس بتقلل الأخبار اللي بتروح للموديل)
DEAL_KEYWORDS = [
    "arms sale", "arms deal", "weapons sale", "weapons deal", "defence deal",
    "defense deal", "defence contract", "defense contract", "contract award",
    "awarded a contract", "signs contract", "signed a contract", "framework agreement",
    "letter of offer", "export approval", "export licence", "export license",
    "arms export", "military sale", "arms package", "weapons package",
    "procurement", "tender", "request for proposals", "delivery of", "handover",
    "dsca", "36(b)", "congress notified", "notified congress", "foreign military sale",
    "direct commercial sale", "arms shipment", "weapons shipment",
    "arms trafficking", "weapons trafficking", "arms smuggling", "weapons smuggling",
    "arms embargo", "embargo violation", "sanctions violation", "seized weapons",
    "weapons cache", "arms cache", "illicit arms", "small arms trafficking",
    "diverted weapons", "weapons diversion", "black market weapons",
    "صفقة أسلحة", "صفقات أسلحة", "بيع أسلحة", "تصدير أسلحة", "شحنة أسلحة",
    "تهريب أسلحة", "حظر تسليح", "ضبط أسلحة", "مخزن أسلحة", "مناقصة",
]

# أقصى عدد أخبار صفقات بتروح للموديل في دورة واحدة
MAX_DEAL_CANDIDATES = 14

# كلمات لازم تظهر في الخبر عشان نقبل وصف «غير مشروعة» (حماية من التخمين)
ILLICIT_KEYWORDS = [
    "smuggl", "traffick", "seized", "seizure", "intercept", "embargo",
    "sanction", "illicit", "illegal", "black market", "divert", "diversion",
    "contraband", "arms cache", "weapons cache", "militia", "armed group",
    "terrorist", "insurgent", "rebel", "cartel", "gang",
    "تهريب", "مهرب", "ضبط", "ضبطية", "حظر تسليح", "عقوبات", "تحويل مسار",
    "غير قانوني", "ميليشيا", "جماعة مسلحة", "إرهابي", "سوق سوداء",
]

# ---------- التقييم القانوني (معاهدة تجارة الأسلحة ATT) ----------
ASSESS_RESPONSIBLE = "مسؤولة"
ASSESS_IRRESPONSIBLE = "غير مسؤولة"
ASSESS_SUSPECTED = "مشتبه فيها"
ASSESS_UNDETERMINED = "غير محدد"
ASSESSMENTS = (ASSESS_RESPONSIBLE, ASSESS_IRRESPONSIBLE, ASSESS_SUSPECTED, ASSESS_UNDETERMINED)

# أساس التقييم: مواد معاهدة تجارة الأسلحة
ATT_ART6 = "المادة 6 — حظر النقل"
ATT_ART7 = "المادة 7 — تقييم مخاطر التصدير"
ATT_ART9 = "المادة 9 — المرور العابر"
ATT_ART10 = "المادة 10 — الوساطة"
ATT_ART11 = "المادة 11 — منع تحويل الوجهة"
ATT_NONE = "غير مسجل"
ATT_BASES = (ATT_ART6, ATT_ART7, ATT_ART9, ATT_ART10, ATT_ART11, ATT_NONE)

# عمود «المادة المخالفة»: مادة مخالفة، أو متوافقة، أو غير محدد
ATT_COMPLIANT = "متوافقة"
ATT_UNDETERMINED = "غير محدد"
ATT_VIOLATIONS = (ATT_ART6, ATT_ART7, ATT_ART9, ATT_ART10, ATT_ART11,
                  ATT_COMPLIANT, ATT_UNDETERMINED)

# مصدر التقييم: نص المصدر ولا استنتاج الفريق
ASSESS_SRC_SOURCE = "نص المصدر"
ASSESS_SRC_INFERENCE = "استنتاج الفريق"
ASSESS_SRC_UNKNOWN = "غير مسجل"

# تحويل الوجهة (diversion)
DIVERSION_YES = "نعم"
DIVERSION_NO = "لا"
DIVERSION_UNKNOWN = "غير مسجل"
DIVERSION_VALUES = (DIVERSION_YES, DIVERSION_NO, DIVERSION_UNKNOWN)

# الجهة المستلمة النهائية
END_USER_STATE = "دولة"
END_USER_ARMED_GROUP = "جماعة مسلحة"
END_USER_TERROR = "تيار إرهابي"
END_USER_UNKNOWN = "غير معروف"
END_USER_TYPES = (END_USER_STATE, END_USER_ARMED_GROUP, END_USER_TERROR, END_USER_UNKNOWN)

# كلمات لازم تظهر في نص المصدر عشان نقبل وصف «تحويل وجهة»
DIVERSION_KEYWORDS = [
    "divert", "diversion", "re-export", "re-exported", "re-exporting",
    "ended up with", "ended up in", "found their way", "fell into the hands",
    "transferred to", "smuggled to", "reached the", "captured from",
    "seized from", "trafficked to", "leaked to",
    "تحويل مسار", "أعيد تصدير", "إعادة تصدير", "وصلت إلى", "وصلت لـ",
    "استولت عليها", "استولى عليها", "ضبطت من", "سُرّبت", "تسريبت",
]

# ---------- نوع العملية في سلسلة النقل ----------
OP_DIRECT = "نقل مباشر"
OP_REEXPORT = "إعادة تصدير"
OP_DIVERSION = "تحويل وجهة"
OP_CAPTURE = "استيلاء"
OP_SEIZURE = "ضبطية"
OP_TRANSIT = "مرور عابر"
OP_BROKERAGE = "وساطة"
OP_UNKNOWN = "غير مسجل"
OP_TYPES = (OP_DIRECT, OP_REEXPORT, OP_DIVERSION, OP_CAPTURE, OP_SEIZURE,
            OP_TRANSIT, OP_BROKERAGE, OP_UNKNOWN)

# كلمات الاستيلاء (سلاح وقع في إيد جماعة مسلحة)
CAPTURE_KEYWORDS = [
    "captured", "seized by", "seized from", "confiscated by", "took over",
    "fell into the hands of", "captured weapons", "captured stockpile",
    "استولى", "استولت", "استولوا", "سيطر على", "سيطروا على", "غنائم",
]

# ---------- نوع المصدر ----------
SRC_AGENCY = "وكالة أنباء"
SRC_NEWS = "صحيفة/موقع"
SRC_GOV = "منصة حكومية"
SRC_UN = "تقرير أممي"
SRC_RESEARCH = "منظمة بحث"
SRC_SOCIAL = "منصة تواصل اجتماعي"
SRC_OTHER = "أخرى"
SOURCE_TYPES = (SRC_AGENCY, SRC_NEWS, SRC_GOV, SRC_UN, SRC_RESEARCH, SRC_SOCIAL, SRC_OTHER)

SOCIAL_DOMAINS = (
    "x.com", "twitter.com", "facebook.com", "instagram.com", "t.me", "telegram.me",
    "youtube.com", "youtu.be", "tiktok.com", "reddit.com", "threads.net",
    "linkedin.com", "whatsapp.com", "vk.com", "weibo.com",
)
GOV_DOMAINS = (
    "federalregister.gov", "defense.gov", "state.gov", "dsca.mil", "gov.uk",
    "mod.gov.uk", "bundeswehr.de", "defense.gouv.fr", "mfa.gov", "un.org",
)
UN_DOMAINS = ("reliefweb.int", "un.org", "undocs.org", "unmissions.org", "securitycouncilreport.org")

# مصادر سوشيال ميديا (اختياري): ضيف هنا روابط قنوات/حسابات بتوصل RSS.
# سيبه فاضي لو مش عايز رصد سوشيال تلقائي — الصفوف اللي مصدرها سوشيال بتتسجل
# برضه لما تبعت اللينك للبوت، ونوع المصدر بيتكتب صريح.
SOCIAL_FEEDS = []

# ---------- نوع الوثيقة ----------
DOC_CONTRACT = "عقد نهائي"
DOC_MOU = "مذكرة نية (MoU)"
DOC_LOI = "خطاب نوايا (LOI)"
DOC_NOTIFICATION = "إخطار رسمي"
DOC_GOV_ANNOUNCEMENT = "إعلان حكومي"
DOC_UNKNOWN = "غير مسجل"
DOC_TYPES = (DOC_CONTRACT, DOC_MOU, DOC_LOI, DOC_NOTIFICATION, DOC_GOV_ANNOUNCEMENT, DOC_UNKNOWN)

# ---------- معارض السلاح المعروفة (اسم → المكان) ----------
EXHIBITIONS = {
    "idex": "أبوظبي، الإمارات",
    "dsei": "لندن، المملكة المتحدة",
    "eurosatory": "باريس، فرنسا",
    "edex": "القاهرة، مصر",
    "world defense show": "الرياض، السعودية",
    "farnborough": "فارنبورو، المملكة المتحدة",
    "paris air show": "باريس، فرنسا",
    "dubai airshow": "دبي، الإمارات",
    "ausa": "واشنطن، الولايات المتحدة",
    "sofex": "عمّان، الأردن",
    "milipol": "باريس، فرنسا",
    "defexpo": "نيودلهي، الهند",
    "laad": "ريو دي جانيرو، البرازيل",
    "idef": "إسطنبول، تركيا",
    "kadex": "نور سلطان، كازاخستان",
}

# ---------- نوع السطر في السجل ----------
RECORD_DEAL = "صفقة/عقد"
RECORD_DISPLAY = "عرض في معرض"
RECORD_TYPES = (RECORD_DEAL, RECORD_DISPLAY)
