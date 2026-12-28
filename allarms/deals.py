"""سجل صفقات الأسلحة: قراءة وكتابة data/deals.csv، والبحث والإحصاء والتصدير.

ده سجل **مستقل** عن سجل حوادث الأسلحة المتفجرة (incidents.csv). مفيش خلط
بينهم: صفقة مش حادثة، وحادثة مش صفقة.

كل الحساب (القيم، العدّادات، تصنيف الوضع القانوني) بيتعمل بكود عادي،
مش بالموديل، عشان الأرقام تبقى مضمونة ومفيش تخمين.
"""

from __future__ import annotations

import csv
import re
from datetime import date, datetime
from pathlib import Path

from .config_legacy import (
    ASSESS_IRRESPONSIBLE,
    ASSESS_RESPONSIBLE,
    ASSESS_SRC_INFERENCE,
    ASSESS_SRC_SOURCE,
    ASSESS_SRC_UNKNOWN,
    ASSESS_SUSPECTED,
    ASSESS_UNDETERMINED,
    ASSESSMENTS,
    ATT_ART10,
    ATT_ART11,
    ATT_ART6,
    ATT_ART7,
    ATT_ART9,
    ATT_BASES,
    ATT_COMPLIANT,
    ATT_UNDETERMINED,
    ATT_VIOLATIONS,
    ATT_NONE,
    CAPTURE_KEYWORDS,
    DOC_CONTRACT,
    DOC_GOV_ANNOUNCEMENT,
    DOC_LOI,
    DOC_MOU,
    DOC_NOTIFICATION,
    DOC_TYPES,
    DOC_UNKNOWN,
    EXHIBITIONS,
    RECORD_DEAL,
    RECORD_DISPLAY,
    RECORD_TYPES,
    BUYER_TYPES,
    BUYER_ARMED_GROUP,
    BUYER_STATE,
    BUYER_TERROR,
    DAILY_DIR,
    DEAL_CONGRESS,
    DEAL_DELIVERY,
    DEAL_EXPORT_APPROVAL,
    DEAL_OTHER,
    DEAL_SEIZURE,
    DEAL_SIGNED,
    DEAL_STATUSES,
    DEAL_TALKS,
    DEAL_TENDER,
    DEALS_CSV,
    DIVERSION_KEYWORDS,
    DIVERSION_NO,
    DIVERSION_UNKNOWN,
    DIVERSION_VALUES,
    DIVERSION_YES,
    END_USER_ARMED_GROUP,
    END_USER_STATE,
    END_USER_TERROR,
    END_USER_TYPES,
    END_USER_UNKNOWN,
    GOV_DOMAINS,
    OP_BROKERAGE,
    OP_CAPTURE,
    OP_DIRECT,
    OP_DIVERSION,
    OP_REEXPORT,
    OP_SEIZURE,
    OP_TRANSIT,
    OP_TYPES,
    OP_UNKNOWN,
    DEALS_CSV_COLUMNS,
    DEALS_DAILY_SUFFIX,
    EVIDENCE_OFFICIAL,
    EVIDENCE_TYPES,
    EVIDENCE_UNKNOWN,
    ILLICIT_KEYWORDS,
    ILLEGAL,
    LEGAL,
    LEGALITY_UNKNOWN,
    LEGALITY_VALUES,
    NEEDS_REVIEW,
    REPORTS_DIR,
    SOCIAL_DOMAINS,
    SOURCE_TYPES,
    SRC_AGENCY,
    SRC_GOV,
    SRC_NEWS,
    SRC_OTHER,
    SRC_RESEARCH,
    SRC_SOCIAL,
    SRC_UN,
    UN_DOMAINS,
    UNKNOWN,
    VERIFIED,
)
from .incidents import normalize_ar, parse_date, to_int, today_iso


# ---------- العملات ----------
# (نمط البحث، كود العملة اللي بنخزنه)
CURRENCY_PATTERNS = [
    (r"us\$|\$|usd|dollar|dollars|دولار", "USD"),
    (r"€|eur\b|euro|euros|يورو", "EUR"),
    (r"£|gbp|pound sterling|sterling|جنيه إسترليني|إسترليني", "GBP"),
    (r"rub\b|rouble|ruble|روبل", "RUB"),
    (r"inr\b|rupee|روبية", "INR"),
    (r"jpy\b|yen|ين ياباني", "JPY"),
    (r"krw\b|won\b|وون", "KRW"),
    (r"sar\b|riyal|ريال سعودي", "SAR"),
    (r"aed\b|dirham|درهم", "AED"),
    (r"egp\b|egyptian pound|جنيه مصري", "EGP"),
    (r"try\b|lira|ليرة", "TRY"),
    (r"chf\b|swiss franc|فرنك سويسري", "CHF"),
    (r"ils\b|shekel|شيكل", "ILS"),
    (r"sek\b|krona", "SEK"),
    (r"nok\b|krone", "NOK"),
    (r"cad\b|canadian dollar|دولار كندي", "CAD"),
    (r"aud\b|australian dollar|دولار أسترالي", "AUD"),
    (r"brl\b|real\b", "BRL"),
    (r"zar\b|rand\b", "ZAR"),
    (r"cny\b|rmb|yuan|يوان", "CNY"),
    (r"uah\b|hryvnia|هريفنيا", "UAH"),
    (r"pkr\b|pakistani rupee", "PKR"),
    (r"bdt\b|taka", "BDT"),
    (r"kr\b|krona", "SEK"),
]

SCALES = [
    (r"trillion|تریلیون|تريليون|tn\b", 1_000_000_000_000),
    (r"billion|bn\b|مليار|ملیار", 1_000_000_000),
    (r"million|mn\b|mln\b|مليون|ملیون", 1_000_000),
    (r"thousand|k\b|ألف|الف", 1_000),
]

# رقم + (وحدة) — بنلقط الرقم اللي جنبه عملة أو وحدة (مليون/مليار)
NUMBER_RE = re.compile(r"(\d{1,3}(?:[,\u066c]\d{3})+(?:\.\d+)?|\d+(?:[.,]\d+)?)")


def detect_currency(text: str) -> str:
    """كود العملة اللي مذكور في النص، أو «غير مسجل»."""
    low = str(text or "").lower()
    for pattern, code in CURRENCY_PATTERNS:
        if re.search(pattern, low):
            return code
    return UNKNOWN


def detect_scale(text: str) -> int:
    """مضاعف الوحدة (مليون/مليار) اللي في النص، أو 1."""
    low = str(text or "").lower()
    for pattern, factor in SCALES:
        if re.search(pattern, low):
            return factor
    return 1


def parse_value(text: str) -> dict:
    """يستخرج القيمة من نص المصدر: الرقم الكامل + العملة + النص زي ما هو.

    ممنوع التخمين: لو مفيش رقم واضح، القيمة «غير مسجل».
    """
    raw = " ".join(str(text or "").split())
    empty = {"value_amount": UNKNOWN, "currency": UNKNOWN, "value_as_stated": UNKNOWN}
    if not raw:
        return empty

    candidates = []
    for match in NUMBER_RE.finditer(raw):
        token = match.group(1)
        number = token.replace(",", "").replace("\u066c", "")
        try:
            value = float(number)
        except ValueError:
            continue
        window = raw[max(0, match.start() - 25): match.end() + 25]
        has_currency = detect_currency(window) != UNKNOWN
        scale = detect_scale(window)
        score = (2 if has_currency else 0) + (1 if scale > 1 else 0)
        candidates.append((score, -match.start(), value, scale, window, token))

    if not candidates:
        return empty

    # أعلى تقييم، ولو التعادل الأقرب لأول النص (الرقم الأساسي للصفقة)
    candidates.sort(reverse=True)
    score, _, value, scale, window, token = candidates[0]
    if score == 0:  # رقم من غير عملة ولا وحدة = مش قيمة صفقة
        return empty

    amount = int(round(value * scale))
    currency = detect_currency(window)
    return {
        "value_amount": str(amount),
        "currency": currency,
        "value_as_stated": " ".join(token.split()) + (" " + _scale_word(window) if scale > 1 else ""),
    }


def _scale_word(text: str) -> str:
    low = text.lower()
    for pattern, _ in SCALES:
        match = re.search(pattern, low)
        if match:
            return match.group(0)
    return ""


def normalize_status(text: str) -> str:
    """يحوّل وصف الحالة من المصدر لواحدة من الحالات المعتمدة."""
    raw = str(text or "").strip()
    if raw in DEAL_STATUSES:
        return raw
    low = normalize_ar(raw)
    rules = [
        (DEAL_SEIZURE, ["ضبط", "ضبطيه", "seiz", "intercept", "اعتراض", "confiscat"]),
        (DEAL_CONGRESS, ["congress", "كونجرس", "36(b)", "dsca", "notification", "اخطار"]),
        (DEAL_EXPORT_APPROVAL, ["export approval", "export licence", "export license",
                                "license", "licence", "approval", "موافقه تصدير", "ترخيص"]),
        (DEAL_SIGNED, ["sign", "award", "contract", "توقيع", "عقد", "اتفاق"]),
        (DEAL_DELIVERY, ["deliver", "handover", "received", "arriv", "تسليم", "استلام"]),
        (DEAL_TENDER, ["tender", "bid", "proposal", "rfp", "مناقصه", "عطاء"]),
        (DEAL_TALKS, ["talk", "negotiat", "intent", "mou", "مفاوضات", "محادثات", "نوايا"]),
    ]
    for status, words in rules:
        if any(normalize_ar(word) in low for word in words):
            return status
    return DEAL_OTHER


def normalize_buyer_type(text: str) -> str:
    raw = str(text or "").strip()
    if raw in BUYER_TYPES:
        return raw
    low = normalize_ar(raw)
    if any(w in low for w in ("ارهاب", "terror", "تنظيم", "داعش", "القاعده", "isis", "al-qaeda")):
        return BUYER_TERROR
    if any(w in low for w in ("جماعه", "مليشيا", "militia", "armed group", "rebel", "insurgent",
                              "حركه", "فصيل", "قوات")):
        return BUYER_ARMED_GROUP
    if any(w in low for w in ("شركه", "company", "corporate", "corporation", "contractor")):
        return BUYER_COMPANY
    if any(w in low for w in ("دوله", "state", "government", "ministry", "حكومه", "وزاره")):
        return BUYER_STATE
    return raw if raw in BUYER_TYPES else BUYER_STATE


def support_for_illicit(text: str) -> bool:
    """هل في النص كلمات بتدعم وصف «غير مشروعة»؟ (حماية من التخمين)"""
    low = normalize_ar(text)
    return any(normalize_ar(word) in low for word in ILLICIT_KEYWORDS)


def normalize_legality(value: str, evidence_text: str, status: str, evidence_type: str,
                       op_type: str = "") -> str:
    """يحدد الوضع القانوني بصرامة: «غير مشروعة» بس لو فيه دليل في نص المصدر.

    الضبطية (seizure) غير مشروعة بحكم تعريفها، حتى لو خانة الوضع القانوني
    جت «مشروعة» بالغلط — الوصف القانوني ما يتناقضش مع الحالة.
    """
    raw = str(value or "").strip()
    if status == DEAL_SEIZURE:
        return ILLEGAL
    if op_type == OP_CAPTURE:
        return ILLEGAL
    if raw == ILLEGAL or normalize_ar(raw).startswith("غير مشروع"):
        if support_for_illicit(evidence_text):
            return ILLEGAL
        return LEGALITY_UNKNOWN
    if raw in LEGALITY_VALUES:
        return raw
    if evidence_type in (EVIDENCE_OFFICIAL, "بيان حكومي") or status == DEAL_CONGRESS:
        return LEGAL
    return LEGALITY_UNKNOWN


def normalize_evidence_type(text: str) -> str:
    raw = str(text or "").strip()
    if raw in EVIDENCE_TYPES:
        return raw
    low = normalize_ar(raw)
    rules = [
        ("قرار مجلس الامن", "قرار مجلس الأمن"),
        ("panel of experts", "تقرير فريق خبراء أممي"),
        ("فريق خبراء", "تقرير فريق خبراء أممي"),
        ("un report", "تقرير فريق خبراء أممي"),
        ("seiz", "ضبطية رسمية"),
        ("ضبط", "ضبطية رسمية"),
        ("investigat", "تحقيق صحفي موثق"),
        ("تحقيق", "تحقيق صحفي موثق"),
        ("government statement", "بيان حكومي"),
        ("بيان حكومي", "بيان حكومي"),
        ("بيان وزاره", "بيان حكومي"),
        ("notification", "إخطار رسمي (كونجرس/حكومة)"),
        ("congress", "إخطار رسمي (كونجرس/حكومة)"),
        ("federal register", "إخطار رسمي (كونجرس/حكومة)"),
        ("dsca", "إخطار رسمي (كونجرس/حكومة)"),
    ]
    for needle, label in rules:
        if normalize_ar(needle) in low:
            return label
    return EVIDENCE_UNKNOWN


def normalize_att_basis(text: str) -> str:
    """أساس التقييم: مادة من معاهدة تجارة الأسلحة (6/7/11)."""
    raw = str(text or "").strip()
    if raw in ATT_BASES:
        return raw
    low = normalize_ar(raw)
    if any(w in low for w in ("ماده 6", "الماده 6", "article 6", "art. 6", "art 6")):
        return ATT_BASES[0]
    if any(w in low for w in ("ماده 7", "الماده 7", "article 7", "art. 7", "art 7")):
        return ATT_BASES[1]
    if any(w in low for w in ("ماده 9", "الماده 9", "article 9", "art. 9", "art 9",
                              "transit", "transship", "مرور عابر")):
        return ATT_ART9
    if any(w in low for w in ("ماده 10", "الماده 10", "article 10", "art. 10", "art 10",
                              "broker", "وساطه")):
        return ATT_ART10
    if any(w in low for w in ("ماده 11", "الماده 11", "article 11", "art. 11", "art 11")):
        return ATT_ART11
    return ATT_NONE


def normalize_diversion(value: str, evidence_text: str) -> str:
    """تحويل الوجهة: «نعم» بس لو نص المصدر يدعمها."""
    raw = str(value or "").strip()
    low = normalize_ar(raw)
    if raw in DIVERSION_VALUES:
        if raw == DIVERSION_YES and not support_for_diversion(evidence_text):
            return DIVERSION_UNKNOWN
        return raw
    if any(w in low for w in ("نعم", "yes", "true", "حصل")):
        return DIVERSION_YES if support_for_diversion(evidence_text) else DIVERSION_UNKNOWN
    if any(w in low for w in ("لا", "no", "false", "مفيش")):
        return DIVERSION_NO
    return DIVERSION_UNKNOWN


def support_for_diversion(text: str) -> bool:
    low = normalize_ar(text)
    return any(normalize_ar(word) in low for word in DIVERSION_KEYWORDS)


def normalize_end_user_type(text: str, buyer_type: str = "") -> str:
    raw = str(text or "").strip()
    if raw in END_USER_TYPES:
        return raw
    low = normalize_ar(raw)
    if any(w in low for w in ("ارهاب", "terror", "تنظيم", "داعش", "القاعده")):
        return END_USER_TERROR
    if any(w in low for w in ("جماعه", "مليشيا", "militia", "armed group", "rebel",
                              "insurgent", "فصيل", "حركه", "قوات")):
        return END_USER_ARMED_GROUP
    if any(w in low for w in ("دوله", "state", "government", "حكومه", "وزاره")):
        return END_USER_STATE
    # مفيش ذكر للجهة المستلمة النهائية: بنرجع لنوع المشتري كأقرب تصنيف
    if buyer_type in (BUYER_STATE, BUYER_ARMED_GROUP, BUYER_TERROR):
        return {
            BUYER_STATE: END_USER_STATE,
            BUYER_ARMED_GROUP: END_USER_ARMED_GROUP,
            BUYER_TERROR: END_USER_TERROR,
        }[buyer_type]
    return END_USER_UNKNOWN


OFFICIAL_STATUSES = (DEAL_CONGRESS, DEAL_EXPORT_APPROVAL, DEAL_SIGNED, DEAL_DELIVERY, DEAL_TENDER)


def normalize_assessment(value: str, legality: str, status: str, att_basis: str,
                         diversion: str, evidence_text: str, op_type: str = "") -> str:
    """التقييم القانوني للصفقة: مسؤولة/غير مسؤولة/مشتبه فيها/غير محدد.

    «غير مسؤولة» و«مشتبه فيها» مش بيتقبلوا غير بدليل في نص المصدر أو أساس
    من مواد المعاهدة. غير كده «غير محدد».
    """
    raw = str(value or "").strip()
    supported_illicit = (
        status == DEAL_SEIZURE or op_type == OP_CAPTURE or support_for_illicit(evidence_text)
    )
    if raw == ASSESS_IRRESPONSIBLE:
        return ASSESS_IRRESPONSIBLE if supported_illicit else ASSESS_UNDETERMINED
    if raw == ASSESS_SUSPECTED:
        return ASSESS_SUSPECTED if (supported_illicit or att_basis != ATT_NONE) else ASSESS_UNDETERMINED
    if raw == ASSESS_RESPONSIBLE:
        ok = legality == LEGAL and status in OFFICIAL_STATUSES
        return ASSESS_RESPONSIBLE if ok else ASSESS_UNDETERMINED
    # مفيش تقييم من المصدر: بنشتق من الحالة والدليل
    if (diversion == DIVERSION_YES or legality == ILLEGAL
            or status == DEAL_SEIZURE or op_type == OP_CAPTURE):
        return ASSESS_IRRESPONSIBLE
    if legality == LEGAL and status in OFFICIAL_STATUSES:
        return ASSESS_RESPONSIBLE
    return ASSESS_UNDETERMINED


def normalize_assessment_source(value: str, assessment: str, legality: str, status: str,
                                evidence_text: str) -> str:
    """مصدر التقييم: نص المصدر ولا استنتاج الفريق."""
    raw = str(value or "").strip()
    if raw in (ASSESS_SRC_SOURCE, ASSESS_SRC_INFERENCE):
        return raw
    if assessment == ASSESS_UNDETERMINED:
        return ASSESS_SRC_UNKNOWN
    if assessment in (ASSESS_IRRESPONSIBLE, ASSESS_SUSPECTED) and support_for_illicit(evidence_text):
        return ASSESS_SRC_SOURCE
    if assessment == ASSESS_RESPONSIBLE and legality == LEGAL and status in OFFICIAL_STATUSES:
        return ASSESS_SRC_SOURCE
    return ASSESS_SRC_INFERENCE


def normalize_doc_type(text: str) -> str:
    """نوع الوثيقة: عقد نهائي / مذكرة نية / خطاب نوايا / إخطار رسمي / إعلان حكومي."""
    raw = str(text or "").strip()
    if raw in DOC_TYPES:
        return raw
    low = normalize_ar(raw)
    if any(w in low for w in ("مذكره نيه", "mou", "memorandum of understanding")):
        return DOC_MOU
    if any(w in low for w in ("خطاب نوايا", "loi", "letter of intent")):
        return DOC_LOI
    if any(w in low for w in ("اخطار", "notification", "36(b)", "dsca", "federal register")):
        return DOC_NOTIFICATION
    if any(w in low for w in ("اعلان حكومي", "government announcement", "بيان حكومي")):
        return DOC_GOV_ANNOUNCEMENT
    if any(w in low for w in ("عقد نهائي", "contract", "عقد", "sign")):
        return DOC_CONTRACT
    return DOC_UNKNOWN


def detect_exhibition(text: str) -> str:
    """يطلع اسم المعرض ومكانه من نص المصدر لو مذكور."""
    low = normalize_ar(text)
    for name, place in EXHIBITIONS.items():
        if normalize_ar(name) in low:
            return f"{name.upper()} — {place}"
    return UNKNOWN


def support_for_capture(text: str) -> bool:
    low = normalize_ar(text)
    return any(normalize_ar(word) in low for word in CAPTURE_KEYWORDS)


def normalize_op_type(value: str, status: str, diversion: str, evidence_text: str) -> str:
    """نوع العملية في السلسلة: نقل مباشر/إعادة تصدير/تحويل وجهة/استيلاء/ضبطية."""
    raw = str(value or "").strip()
    if raw in OP_TYPES and raw != OP_UNKNOWN:
        if raw == OP_CAPTURE and not support_for_capture(evidence_text):
            return OP_UNKNOWN
        return raw
    low = normalize_ar(raw)
    if diversion == DIVERSION_YES or any(w in low for w in ("تحويل وجهه", "diversion", "divert")):
        return OP_DIVERSION
    if status == DEAL_SEIZURE or any(w in low for w in ("ضبطيه", "seizure", "seized")):
        return OP_SEIZURE
    if support_for_capture(evidence_text) and any(
        w in low for w in ("استيلاء", "capture", "captured")
    ):
        return OP_CAPTURE
    if any(w in low for w in ("اعاده تصدير", "re-export", "reexport")):
        return OP_REEXPORT
    if any(w in low for w in ("مرور عابر", "ترانزيت", "transit", "transship")):
        return OP_TRANSIT
    if any(w in low for w in ("وساطه", "broker", "intermediary broker")):
        return OP_BROKERAGE
    if any(w in low for w in ("نقل مباشر", "direct")):
        return OP_DIRECT
    if status in (DEAL_CONGRESS, DEAL_EXPORT_APPROVAL, DEAL_SIGNED, DEAL_DELIVERY, DEAL_TENDER):
        return OP_DIRECT
    return OP_UNKNOWN


def detect_source_type(url: str, source_name: str = "") -> str:
    """نوع المصدر من الدومين (سوشيال ميديا بتتكتب صريح)."""
    raw = str(url or "").lower()
    name = normalize_ar(source_name)
    for domain in SOCIAL_DOMAINS:
        if domain in raw:
            return SRC_SOCIAL
    for domain in UN_DOMAINS:
        if domain in raw:
            return SRC_UN
    for domain in GOV_DOMAINS:
        if domain in raw:
            return SRC_GOV
    if any(w in name for w in ("federal register", "dsca", "وزاره", "ministry")):
        return SRC_GOV
    if any(w in name for w in ("reliefweb", "un news", "اخبار الامم المتحده")):
        return SRC_UN
    if any(w in name for w in ("reuters", "afp", "tass", "رويترز")):
        return SRC_AGENCY
    if any(w in name for w in ("small arms survey", "sipri", "global initiative")):
        return SRC_RESEARCH
    if raw.startswith("http"):
        return SRC_NEWS
    return SRC_OTHER


def normalize_chain_key(value: str) -> str:
    """مفتاح السلسلة: نص موحّد بيربط حلقات نفس عملية النقل."""
    return normalize_ar(value)


class DealStore:
    """سجل الصفقات كله في ملف CSV واحد. صف واحد لكل صفقة/عملية نقل."""

    def __init__(self, csv_path: Path | str | None = None) -> None:
        self.csv_path = Path(csv_path or DEALS_CSV)
        self._ensure_file()

    # ---------- قراءة وكتابة ----------
    def _ensure_file(self) -> None:
        if not self.csv_path.exists():
            self.csv_path.parent.mkdir(parents=True, exist_ok=True)
            with self.csv_path.open("w", newline="", encoding="utf-8-sig") as f:
                csv.DictWriter(f, fieldnames=DEALS_CSV_COLUMNS).writeheader()

    def rows(self) -> list[dict]:
        """كل الصفوف. الأعمدة الجديدة بتتقرا «غير مسجل» لو الملف قديم."""
        with self.csv_path.open(newline="", encoding="utf-8-sig") as f:
            out = []
            for raw in csv.DictReader(f):
                row = {k: (v or "") for k, v in raw.items()}
                for column in DEALS_CSV_COLUMNS:
                    row.setdefault(column, UNKNOWN)
                    if row[column] == "":
                        row[column] = UNKNOWN
                out.append(row)
            return out

    def _append(self, row: dict) -> None:
        with self.csv_path.open("a", newline="", encoding="utf-8-sig") as f:
            csv.DictWriter(f, fieldnames=DEALS_CSV_COLUMNS).writerow(row)

    def next_id(self) -> str:
        numbers = [
            int(m.group(1))
            for r in self.rows()
            if (m := re.fullmatch(r"DL-(\d+)", r.get("id", "")))
        ]
        return f"DL-{max(numbers, default=0) + 1:04d}"

    # ---------- تجهيز الصف ----------
    def build_row(self, record: dict) -> dict:
        """يحوّل بيانات الموديل/المصدر لصف كامل، ويملأ الناقص بـ«غير مسجل»."""
        row = {col: UNKNOWN for col in DEALS_CSV_COLUMNS}
        for key in DEALS_CSV_COLUMNS:
            value = record.get(key)
            if value not in (None, "", []):
                row[key] = " ".join(str(value).split())

        existing_id = str(record.get("id") or "").strip()
        row["id"] = existing_id if existing_id and existing_id != UNKNOWN else self.next_id()
        row["deal_date"] = parse_date(record.get("deal_date")) or UNKNOWN
        row["date_collected"] = parse_date(record.get("date_collected")) or today_iso()

        # القيمة: رقم كامل + عملة. لو القيمة جاية نص، بنحللها بكود.
        value = record.get("value_amount")
        stated = str(record.get("value_as_stated") or "").strip()
        amount = to_int(value)
        if amount is None and stated and stated != UNKNOWN:
            parsed = parse_value(stated)
            amount = to_int(parsed["value_amount"])
            if row["currency"] == UNKNOWN:
                row["currency"] = parsed["currency"]
        row["value_amount"] = str(amount) if amount is not None else UNKNOWN
        if row["currency"] == UNKNOWN:
            row["currency"] = detect_currency(stated) if stated else UNKNOWN
        row["value_as_stated"] = stated or UNKNOWN

        row["status"] = normalize_status(row["status"])
        row["buyer_type"] = normalize_buyer_type(row["buyer_type"])
        row["evidence_type"] = normalize_evidence_type(row["evidence_type"])
        evidence_text = " ".join(
            str(record.get(key, ""))
            for key in ("note", "weapon_system", "buyer", "seller", "legality_reason")
        )
        row["diversion"] = normalize_diversion(
            record.get("diversion"),
            f"{evidence_text} {record.get('diversion_detail', '')}",
        )
        row["op_type"] = normalize_op_type(
            record.get("op_type"), row["status"], row["diversion"], evidence_text
        )
        row["legality"] = normalize_legality(
            record.get("legality"), evidence_text, row["status"], row["evidence_type"],
            row["op_type"],
        )
        if row["legality"] == ILLEGAL and row["legality_reason"] == UNKNOWN:
            row["legality_reason"] = "غير محدد في المصدر"
        raw_type = str(row.get("record_type", "") or "").strip()
        if raw_type not in RECORD_TYPES:
            row["record_type"] = (
                RECORD_DISPLAY if row["exhibition"] not in ("", UNKNOWN) and row["status"] == DEAL_OTHER
                else RECORD_DEAL
            )
        else:
            row["record_type"] = raw_type
        row["doc_type"] = normalize_doc_type(row["doc_type"])
        if row["doc_type"] in (DOC_MOU, DOC_LOI) and row["status"] == DEAL_SIGNED:
            # مذكرة نية أو خطاب نوايا ≠ عقد موقّع
            row["status"] = DEAL_TALKS
        if row["exhibition"] == UNKNOWN:
            found = detect_exhibition(f"{evidence_text} {record.get('note', '')}")
            if found != UNKNOWN:
                row["exhibition"] = found
        row["source_type"] = (
            row["source_type"] if row["source_type"] in SOURCE_TYPES
            else detect_source_type(row["source_url"], row["source_name"])
        )
        row["att_basis"] = normalize_att_basis(row["att_basis"])
        if row["diversion"] == DIVERSION_YES and row["att_basis"] == ATT_NONE:
            # تحويل الوجهة أساسه المادة 11 (منع التحويل) بحكم التعريف
            row["att_basis"] = ATT_ART11
        if row["end_user"] == UNKNOWN:
            row["end_user"] = row["buyer"]
        row["end_user_type"] = normalize_end_user_type(row["end_user_type"], row["buyer_type"])
        row["assessment"] = normalize_assessment(
            record.get("assessment"), row["legality"], row["status"],
            row["att_basis"], row["diversion"], evidence_text, row["op_type"],
        )
        row["assessment_source"] = normalize_assessment_source(
            record.get("assessment_source"), row["assessment"], row["legality"],
            row["status"], evidence_text,
        )
        # عمود «المادة المخالفة»: مادة مخالفة، أو متوافقة، أو غير محدد
        violation = str(row.get("att_violation", "") or "").strip()
        if violation not in ATT_VIOLATIONS:
            if row["assessment"] == ASSESS_RESPONSIBLE:
                violation = ATT_COMPLIANT
            elif row["assessment"] == ASSESS_IRRESPONSIBLE:
                violation = row["att_basis"] if row["att_basis"] != ATT_NONE else ATT_UNDETERMINED
            else:
                violation = ATT_UNDETERMINED
        row["att_violation"] = violation
        if row["origin"] == UNKNOWN:
            row["origin"] = row["seller"]
        if row["chain_key"] == UNKNOWN:
            row["chain_key"] = f"{row['origin']}|{row['seller']}|{row['end_user']}"
        if row["verification"] not in (VERIFIED, NEEDS_REVIEW):
            row["verification"] = NEEDS_REVIEW
        return row

    # ---------- منع التكرار ----------
    @staticmethod
    def duplicate_key(row: dict) -> tuple:
        """مفتاح التكرار: نفس اللينك، أو نفس اليوم والمشتري والبائع والقيمة/المنظومة."""
        iso = parse_date(row.get("deal_date")) or ""
        buyer = normalize_ar(row.get("buyer", ""))
        seller = normalize_ar(row.get("seller", ""))
        amount = row.get("value_amount", UNKNOWN)
        if buyer and buyer != normalize_ar(UNKNOWN):
            if amount not in ("", UNKNOWN):
                return ("deal", iso, buyer, seller, amount, row.get("currency", ""))
            return ("deal", iso, buyer, seller, normalize_ar(row.get("weapon_system", ""))[:60])
        return ("url", str(row.get("source_url", "")).strip().lower())

    def find_duplicate(self, row: dict) -> dict | None:
        key = self.duplicate_key(row)
        url = str(row.get("source_url", "")).strip().lower()
        for existing in self.rows():
            if url and url != UNKNOWN.lower() and url == existing.get("source_url", "").strip().lower():
                return existing
            if self.duplicate_key(existing) == key:
                return existing
        return None

    # ---------- سلاسل النقل ----------
    def next_chain_id(self) -> str:
        numbers = [
            int(m.group(1))
            for r in self.rows()
            if (m := re.fullmatch(r"CH-(\d+)", r.get("chain_id", "")))
        ]
        return f"CH-{max(numbers, default=0) + 1:04d}"

    def resolve_chain_id(self, row: dict) -> str:
        """بيربط الحلقة بسلسلة موجودة: بنفس المفتاح، أو الحلقة اللي قبلها."""
        key = normalize_chain_key(row.get("chain_key", ""))
        existing = self.rows()
        for other in existing:
            if other.get("chain_id") in ("", UNKNOWN):
                continue
            if key and normalize_chain_key(other.get("chain_key", "")) == key:
                return other["chain_id"]
        # ربط تلقائي: نفس المنشأ، والبائع الحالي هو المستلم النهائي في حلقة سابقة
        seller_n = normalize_ar(row.get("seller", ""))
        origin_n = normalize_ar(row.get("origin", ""))
        for other in existing:
            if other.get("chain_id") in ("", UNKNOWN):
                continue
            if (normalize_ar(other.get("end_user", "")) == seller_n
                    and normalize_ar(other.get("origin", "")) == origin_n):
                return other["chain_id"]
        return self.next_chain_id()

    def chains(self, from_date=None, to_date=None, min_segments: int = 2) -> list[dict]:
        """السلاسل اللي فيها أكتر من حلقة (بفلتر التاريخ)."""
        return chains_from_rows(self._filtered(from_date=from_date, to_date=to_date), min_segments)

    def chains_on(self, day: str | None = None, min_segments: int = 2) -> list[dict]:
        """سلاسل الصفقات اللي اتجمعت في يوم معين."""
        return chains_from_rows(self.rows_on(day), min_segments)


    def add(self, record: dict) -> dict:
        """يضيف صفقة جديدة، ولو موجودة بيرجّع الصف القديم بدل ما يكرر."""
        row = self.build_row(record)
        duplicate = self.find_duplicate(row)
        if duplicate:
            return {
                "status": "duplicate",
                "existing_id": duplicate.get("id", ""),
                "message": f"الصفقة دي موجودة بالفعل برقم {duplicate.get('id', '')} — مش هتتكرر.",
            }
        row["chain_id"] = self.resolve_chain_id(row)
        self._append(row)
        return {"status": "saved", "id": row["id"], "row": row}

    # ---------- بحث ----------
    def _filtered(
        self,
        status: str | None = None,
        buyer: str | None = None,
        seller: str | None = None,
        legality: str | None = None,
        buyer_type: str | None = None,
        from_date: str | None = None,
        to_date: str | None = None,
        keyword: str | None = None,
    ) -> list[dict]:
        start, end = parse_date(from_date), parse_date(to_date)
        needle = normalize_ar(keyword) if keyword else ""
        buyer_n = normalize_ar(buyer) if buyer and buyer != UNKNOWN else ""
        seller_n = normalize_ar(seller) if seller and seller != UNKNOWN else ""
        out = []
        for row in self.rows():
            if status and row.get("status") != status:
                continue
            if legality and row.get("legality") != legality:
                continue
            if buyer_type and row.get("buyer_type") != buyer_type:
                continue
            if buyer_n and buyer_n not in normalize_ar(row.get("buyer", "")):
                continue
            if seller_n and seller_n not in normalize_ar(row.get("seller", "")):
                continue
            day = parse_date(row.get("deal_date")) or parse_date(row.get("date_collected"))
            if start and (not day or day < start):
                continue
            if end and (not day or day > end):
                continue
            if needle:
                haystack = normalize_ar(
                    " ".join(
                        row.get(k, "")
                        for k in ("weapon_system", "buyer", "seller", "note",
                                  "status", "source_name", "legality_reason")
                    )
                )
                if needle not in haystack:
                    continue
            out.append(row)
        out.sort(key=lambda r: (r.get("deal_date", ""), r.get("id", "")), reverse=True)
        return out

    def search(self, limit: int = 20, **filters) -> list[dict]:
        rows = self._filtered(**filters)
        return rows[: max(1, min(int(limit or 20), 100))]

    def illicit(self, from_date=None, to_date=None) -> list[dict]:
        """صفقات/عمليات النقل غير المشروعة بس."""
        return self._filtered(legality=ILLEGAL, from_date=from_date, to_date=to_date)

    # ---------- إحصاء ----------
    def stats(self, group_by: str = "status", from_date=None, to_date=None,
              legality: str | None = None) -> dict:
        rows = self._filtered(from_date=from_date, to_date=to_date, legality=legality)
        totals = {
            "deals": len(rows),
            "value_usd": 0,
            "value_eur": 0,
            "rows_without_value": 0,
            "rows_without_link": 0,
            "illegal": 0,
            "irresponsible": 0,
            "suspected": 0,
            "diversions": 0,
            "captures": 0,
            "seizures": 0,
            "violations": 0,
            "displays": 0,
        }
        groups: dict[str, dict] = {}
        for row in rows:
            amount = to_int(row.get("value_amount"))
            currency = row.get("currency", UNKNOWN)
            if amount is None:
                totals["rows_without_value"] += 1
            elif currency == "USD":
                totals["value_usd"] += amount
            elif currency == "EUR":
                totals["value_eur"] += amount
            if not str(row.get("source_url", "")).strip() or row.get("source_url") == UNKNOWN:
                totals["rows_without_link"] += 1
            if row.get("legality") == ILLEGAL:
                totals["illegal"] += 1
            if row.get("assessment") == ASSESS_IRRESPONSIBLE:
                totals["irresponsible"] += 1
            if row.get("assessment") == ASSESS_SUSPECTED:
                totals["suspected"] += 1
            if row.get("diversion") == DIVERSION_YES:
                totals["diversions"] += 1
            if row.get("op_type") == OP_CAPTURE:
                totals["captures"] += 1
            if row.get("op_type") == OP_SEIZURE:
                totals["seizures"] += 1
            if row.get("record_type") == RECORD_DISPLAY:
                totals["displays"] += 1
            if row.get("att_violation") in (ATT_ART6, ATT_ART7, ATT_ART9, ATT_ART10, ATT_ART11):
                totals["violations"] += 1

            if group_by == "month":
                label = (parse_date(row.get("deal_date")) or "")[:7] or UNKNOWN
            elif group_by == "buyer":
                label = row.get("buyer") or UNKNOWN
            elif group_by == "seller":
                label = row.get("seller") or UNKNOWN
            elif group_by == "buyer_type":
                label = row.get("buyer_type") or UNKNOWN
            elif group_by == "legality":
                label = row.get("legality") or UNKNOWN
            elif group_by == "evidence":
                label = row.get("evidence_type") or UNKNOWN
            elif group_by == "weapon":
                label = row.get("weapon_system") or UNKNOWN
            elif group_by == "assessment":
                label = row.get("assessment") or UNKNOWN
            elif group_by == "att_basis":
                label = row.get("att_basis") or UNKNOWN
            elif group_by == "diversion":
                label = row.get("diversion") or UNKNOWN
            elif group_by == "att_violation":
                label = row.get("att_violation") or UNKNOWN
            elif group_by == "record_type":
                label = row.get("record_type") or UNKNOWN
            elif group_by == "doc_type":
                label = row.get("doc_type") or UNKNOWN
            elif group_by == "exhibition":
                label = row.get("exhibition") or UNKNOWN
            elif group_by == "op_type":
                label = row.get("op_type") or UNKNOWN
            elif group_by == "source_type":
                label = row.get("source_type") or UNKNOWN
            elif group_by == "chain":
                label = row.get("chain_id") or UNKNOWN
            elif group_by == "end_user_type":
                label = row.get("end_user_type") or UNKNOWN
            elif group_by == "none":
                label = "الإجمالي"
            else:
                label = row.get("status") or UNKNOWN
            bucket = groups.setdefault(
                label,
                {"label": label, "deals": 0, "value_usd": 0, "value_eur": 0, "illegal": 0},
            )
            bucket["deals"] += 1
            if amount is not None and currency == "USD":
                bucket["value_usd"] += amount
            elif amount is not None and currency == "EUR":
                bucket["value_eur"] += amount
            if row.get("legality") == ILLEGAL:
                bucket["illegal"] += 1

        ordered = sorted(groups.values(), key=lambda g: (-g["deals"], g["label"]))
        return {"totals": totals, "groups": ordered, "group_by": group_by}

    def cumulative(self) -> dict:
        rows = self.rows()
        dates = sorted(
            d for r in rows
            if (d := (parse_date(r.get("deal_date")) or parse_date(r.get("date_collected"))))
        )
        return {
            "since": dates[0] if dates else None,
            "deals": len(rows),
            "illegal": sum(1 for r in rows if r.get("legality") == ILLEGAL),
            "value_usd": sum(
                to_int(r.get("value_amount")) or 0
                for r in rows if r.get("currency") == "USD"
            ),
        }

    def rows_on(self, day: str | None = None) -> list[dict]:
        """الصفقات اللي اتجمعت في يوم معين (الافتراضي: النهاردة)."""
        target = parse_date(day) or today_iso()
        return [r for r in self.rows() if r.get("date_collected") == target]

    def deals_dated(self, day: str | None = None) -> list[dict]:
        """الصفقات اللي تاريخها نفس اليوم (مش تاريخ الجمع)."""
        target = parse_date(day) or today_iso()
        return [r for r in self.rows() if parse_date(r.get("deal_date")) == target]

    # ---------- تصدير ----------
    def export_day_csv(self, day: str | None = None) -> dict:
        """ملف CSV منفصل لصفقات يوم واحد: data/daily/YYYY-MM-DD_deals.csv"""
        day = parse_date(day) or today_iso()
        rows = self.rows_on(day)
        DAILY_DIR.mkdir(parents=True, exist_ok=True)
        path = DAILY_DIR / f"{day}{DEALS_DAILY_SUFFIX}.csv"
        with path.open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=DEALS_CSV_COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
        return {"status": "ok", "day": day, "rows": len(rows), "file": str(path)}

    def export_csv(self, from_date=None, to_date=None, name: str = "deals") -> dict:
        rows = self._filtered(from_date=from_date, to_date=to_date)
        if not rows:
            return {"error": "مفيش صفقات في المدى الزمني ده."}
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M")
        path = REPORTS_DIR / f"{name}_{stamp}.csv"
        with path.open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=DEALS_CSV_COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
        return {"status": "ok", "format": "csv", "rows": len(rows), "file": str(path)}

    def export_xlsx(self, path: Path | str | None = None) -> dict:
        """مصنف Excel: السجل الكامل + الإحصاءات + شيت لكل يوم."""
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font
        except ImportError:
            return {"error": "مكتبة openpyxl مش متسطّبة. شغّل: pip install -r requirements.txt"}

        from config import DEALS_XLSX

        rows = self.rows()
        target = Path(path or DEALS_XLSX)
        target.parent.mkdir(parents=True, exist_ok=True)
        workbook = Workbook()

        def fill(sheet, data_rows: list[dict]) -> None:
            sheet.sheet_view.rightToLeft = True
            sheet.append(DEALS_CSV_COLUMNS)
            for cell in sheet[1]:
                cell.font = Font(bold=True)
            for row in data_rows:
                sheet.append([row.get(column, "") for column in DEALS_CSV_COLUMNS])
            sheet.freeze_panes = "A2"

        full = workbook.active
        full.title = "سجل الصفقات"
        fill(full, rows)

        stats_sheet = workbook.create_sheet("الإحصاءات")
        stats_sheet.sheet_view.rightToLeft = True
        stats_sheet.append(["إجمالي الصفقات", len(rows)])
        stats_sheet.append(["غير مشروعة", sum(1 for r in rows if r.get("legality") == ILLEGAL)])
        stats_sheet.append([])
        for title, key in (
            ("لكل حالة", "status"),
            ("لكل دولة مشترية", "buyer"),
            ("لكل بائع", "seller"),
            ("لكل نوع مشتري", "buyer_type"),
            ("لكل وضع قانوني", "legality"),
        ):
            stats_sheet.append([title])
            stats_sheet.append(["القيمة", "عدد"])
            buckets: dict[str, int] = {}
            for row in rows:
                label = row.get(key) or UNKNOWN
                buckets[label] = buckets.get(label, 0) + 1
            for label in sorted(buckets, key=lambda k: -buckets[k]):
                stats_sheet.append([label, buckets[label]])
            stats_sheet.append([])

        workbook.save(str(target))
        return {"status": "ok", "file": str(target), "rows": len(rows)}


def chains_from_rows(rows: list[dict], min_segments: int = 2) -> list[dict]:
    """تجميع صفوف في سلاسل نقل: منشأ → مصدّر → وسيط → مستلم نهائي."""
    groups: dict[str, list[dict]] = {}
    for row in rows:
        chain = row.get("chain_id") or UNKNOWN
        if chain in ("", UNKNOWN):
            continue
        groups.setdefault(chain, []).append(row)
    out = []
    for chain_id, segments in groups.items():
        segments.sort(key=lambda r: (r.get("deal_date", ""), r.get("id", "")))
        out.append(
            {
                "chain_id": chain_id,
                "length": len(segments),
                "origin": segments[0].get("origin", UNKNOWN),
                "end_user": segments[-1].get("end_user", UNKNOWN),
                "op_types": [r.get("op_type", UNKNOWN) for r in segments],
                "segments": segments,
            }
        )
    out = [c for c in out if c["length"] >= min_segments]
    out.sort(key=lambda c: (-c["length"], c["chain_id"]))
    return out


def deal_value_label(row: dict) -> str:
    """نص القيمة للعرض: «300 مليون USD» أو النص زي ما المصدر قاله."""
    amount = to_int(row.get("value_amount"))
    currency = row.get("currency", UNKNOWN)
    if amount is None:
        stated = row.get("value_as_stated", UNKNOWN)
        return stated if stated and stated != UNKNOWN else UNKNOWN
    label = _compact_amount(amount)
    if currency and currency != UNKNOWN:
        return f"{label} {currency}"
    stated = row.get("value_as_stated", UNKNOWN)
    return f"{label} ({stated})" if stated and stated != UNKNOWN else label


def _compact_amount(amount: int) -> str:
    if amount >= 1_000_000_000:
        return f"{amount / 1_000_000_000:.2f}".rstrip("0").rstrip(".") + " مليار"
    if amount >= 1_000_000:
        return f"{amount / 1_000_000:.2f}".rstrip("0").rstrip(".") + " مليون"
    if amount >= 1_000:
        return f"{amount / 1_000:.2f}".rstrip("0").rstrip(".") + " ألف"
    return str(amount)


def today() -> str:
    return date.today().isoformat()
