"""عمود «الأثر» بنص المصدر الحرفي.

قاعدة صارمة: جملة واحدة بس من متن المقال، بشرط إن فيها كلمة أثر صريحة،
ومفيش فيها أي علامة على إنها عنوان/مينيو/كلام سياسي. لو مفيش جملة مطابقة -> نص فاضي.
"""
from __future__ import annotations

import re

HARM_WORDS = [
    "قتل", "قتلى", "قتيل", "شهيد", "شهداء", "جرحى", "جريح", "مصابين", "إصابات", "اصابات",
    "أضرار", "اضرار", "تدمير", "دمار", "انهيار", "إنهيار", "تضرر", "تشييع", "نزوح", "نازحين",
    "مبانٍ", "مباني", "منازل", "مساكن", "بيوت", "مستشفى", "مستشفيات", "مدرسة", "مدارس",
    "سوق", "أسواق", "مرفق", "مرافق", "شبكة مياه", "كهرباء", "مخيم", "مأوى", "جسر", "محطة",
    "killed", "dead", "injured", "wounded", "casualties", "damaged", "destroyed",
    "flattened", "razed", "displaced", "hospital", "school", "market",
]
HARM_NOUNS = [
    "قتلى", "قتيل", "جرحى", "جريح", "مصابين", "إصابات", "اصابات", "شهداء", "شهيد",
    "منازل", "مبانٍ", "مباني", "مستشفى", "مستشفيات", "مدرسة", "مدارس", "سوق", "أسواق",
    "مرفق", "مرافق", "شبكة مياه", "نازحين", "نزوح", "مخيم", "مأوى", "جسر", "محطة",
    "killed", "dead", "injured", "wounded", "casualties", "displaced", "hospital",
    "school", "market", "buildings", "homes",
]
HARM_VERBS = [
    "أسفر عن", "اسفر عن", "أدى إلى", "ادى الى", "خلف", "خلفت", "قتل", "قتلت", "أصاب", "اصاب",
    "دُمّر", "دمر", "دمّرت", "انهار", "تضرر", "تضررت", "نزح", "سقط", "استهدف", "استهدفت",
    "أوقع", "اوقع", "killed", "injured", "destroyed", "damaged", "hit", "struck", "wounded",
]
ALWAYS_REJECT = [
    "http", "t.co/", "www.", "&#", "Executive Director", "Key Findings", "Editor", "Director",
    "Conflicts ", "Advertisement", "Photo:", "Video:", "Reuters", "AFP", "dpa", "with AFP",
    "September 2026", "::", "--", "—", "..",
]
    "اقرأ", "أقرأ", "إقرأ", "اقرا", "بيان", "وزارة", "تعازي", "أعرب عن", "اعرب عن",
    "ندد", "شجب", "رحب", "وللتوضيح", "متابعة", "تتابع",
]
STRONG_IMPACT = [
    "قتل", "قتلى", "قتيل", "شهيد", "شهداء", "جرحى", "جريح", "مصابين", "إصابات", "اصابات",
    "أضرار", "اضرار", "تدمير", "دمار", "انهيار", "إنهيار", "تضرر", "تشييع", "نزوح", "نازحين",
    "killed", "dead", "injured", "wounded", "casualties", "damaged", "destroyed",
    "flattened", "razed", "displaced",
]
REJECT_IF_STATEMENT = [
    "طالب", "دعا", "أكد", "اكد", "شدد", "ناشد", "قال إن", "قال ان", "بيان", "صرح", "أعلن", "اعلن",
    "متابعة", "تتابع", "متابع", "أخبار", "اخبار", "حذر", "أشار", "اشار", "أوضح", "اوضح",
]
NO_INFO_MARKERS = [
    "لم تتوفر", "لم يُعرف", "لم يعرف", "لم يتسن", "لم يتسنَّ", "لم ترد معلومات", "لم يذكر",
    "لم تعلن", "لم يصدر", "لم يتضح", "no information", "not immediately known",
]
BAD_MARKERS = [
    "menu", "الرئيسية", "منوعات", "رياضة", "ثقافة", "تسجيل الدخول", "اشترك", "اقرأ أيضا",
    "اقرأ أيضاً", "الأكثر قراءة", "تخطي إلى المحتوى", "تخطى إلى المحتوى", "أخبار محلية",
    "أقسام", "شاهد استمع", "سياسة الخصوصية", "جميع الحقوق محفوظة", "cookie", "تطورات",
    "اتصل بنا", "من نحن", "الوسوم", "شارك", "تعليقات", "newsletter", "subscribe", "sign in",
    "اخبار", "أخبار", "متابعة", "تتابع", "متابع", "Recommended Stories", "Listen Listen",
    "Save Share", "Facebook Tweet", "Suivez nous", "النسخه الورقية", "MEO tag", "replace 123",
    "Top news", "Kremlin says", "list of 4 items", "احتجاج", "تقارير فيديو",
    "سفيرة بريطانيا", "حمزة مصطفى", "وزير الإسكان",
]
INCIDENT_VERBS = [
    "أسفر", "اسفر", "أدى", "ادى", "قتل", "قتلت", "قُتل", "أصاب", "اصاب", "دُمّر", "دمر", "دمّرت",
    "انهار", "سقط", "استهدف", "استهدفت", "أوقع", "اوقع", "خلف", "خلفت", "تضرر", "تضررت",
    "killed", "injured", "destroyed", "damaged", "hit", "struck", "wounded", "razed", "flattened",
]
_DATE_PREFIX = re.compile(r"^\s*(?:\d{4}/\d{1,2}/\d{1,2}|\d{1,2}/\d{1,2}/\d{4}|\d{1,2}:\d{2}|0\s)")
_SPLIT = re.compile(r"(?<=[.!؟])\s+|\n+|؛")


_MONTH_YEAR = re.compile(
    r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+20\d\d\b")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_CAPS3 = re.compile(r"^(?:[A-Z][a-z]+\s+){3,}")
_DATE_INSIDE = re.compile(r"\b\d{1,2}/\d{1,2}/?\d{0,4}\b|/20\d\d\b")


def impact_quote(text: str, max_len: int = 220) -> str:
    """جملة أثر واحدة من متن المصدر، أو نص فاضي."""
    if not text:
        return ""
    text = re.sub(r"\s+", " ", text).strip()
    for sentence in _SPLIT.split(text):
        s = sentence.strip(" -–—|·")
        if len(s) < 25:
            continue
        low = s.lower()
        if any(b.lower() in low for b in BAD_MARKERS):
            continue
        if any(k in s for k in NO_INFO_MARKERS):
            continue
        s = re.sub(r"^[\s\d/:.,،\-–—()]*?(?=[\u0621-\u064aA-Za-z])", "", s).strip()
        s = re.sub(r"^(?:ال\S+\s+)?\d{1,2}\s+\S+(?:\s+\S+)?\s+\d{4}\s*(?:ساعة\s*\d{1,2}:\d{2})?\s*(?:سريع)?[:\-–—]?\s*", "", s).strip()
        s = re.sub(r"^(?:سريع|عاجل)\s*[:\-–—]\s*", "", s).strip()
        if len(s) < 25:
            continue
        if any(k in s for k in ALWAYS_REJECT):
            continue
        if re.search(r"(?:^|\s)(?:https?://|t\.co|www\.)", s):
            continue
        if _EMAIL.search(s) or _MONTH_YEAR.search(s) or _CAPS3.match(s):
            continue
        if _DATE_INSIDE.search(s):
            continue
        if len(s) > 220:
            continue
        if not any(v.lower() in low for v in HARM_VERBS):
            continue
        if not any(n.lower() in low for n in HARM_NOUNS):
            continue
        if any(k in s for k in REJECT_IF_STATEMENT) and not any(
                k in s for k in ("قتل", "قتلى", "قتيل", "جرحى", "مصابين", "أضرار", "اضرار",
                                 "تدمير", "انهيار", "نزوح", "منازل", "مبانٍ", "مباني")):
            continue
        if len(s.split()) < 6:
            continue
        if _DATE_PREFIX.match(s):
            continue
        if "|" in s or "::" in s:
            continue
        if not any(v in s for v in INCIDENT_VERBS) and not re.search(r"\d", s):
            continue
        out = s[:max_len].strip()
        arabic = sum(1 for ch in out if "\u0600" <= ch <= "\u06ff")
        if arabic < max(6, len(out) * 0.2):
            out = "(المصدر بالإنجليزية) " + out
        return out
    return ""
