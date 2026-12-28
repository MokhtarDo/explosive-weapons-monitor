"""أدوات نصية مشتركة: تطبيع عربي، تحويل الأرقام، تواريخ ISO.

منقولة بمنطقها من مشروع محمد (incidents.py) عشان قواعد السجل تفضل زي ما هي.
"""
from __future__ import annotations

import re
from datetime import date, datetime

UNKNOWN = "غير مسجل"

_DIACRITICS = re.compile(r"[\u0617-\u061A\u064B-\u0652\u0670\u06D6-\u06ED]")
_AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def normalize_ar(text: str) -> str:
    """تطبيع عربي: شيل التشكيل، وحّد الهمزات والألف والتاء المربوطة والياء، واضغط المسافات."""
    value = str(text or "")
    value = value.translate(_AR_DIGITS)
    value = _DIACRITICS.sub("", value)
    value = re.sub("[إأآٱ]", "ا", value)
    value = value.replace("ى", "ي").replace("ؤ", "و").replace("ئ", "ي").replace("ة", "ه")
    value = re.sub(r"[^\w\s]", " ", value)
    return re.sub(r"\s+", " ", value).strip().lower()


def to_int(value) -> int | None:
    """رقم صحيح من نص. المدى («12-15») أو الكلمات («عشرات») بترجع None — مفيش تخمين."""
    if value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if value.is_integer() else None
    text = str(value).translate(_AR_DIGITS).strip()
    if not text or text == UNKNOWN:
        return None
    if re.fullmatch(r"\d{1,3}(?:[,\u066c]\d{3})+", text):
        return int(re.sub(r"[,\u066c]", "", text))
    if re.fullmatch(r"\d+", text):
        return int(text)
    return None


def parse_date(value) -> str | None:
    """تاريخ ISO صالح (YYYY-MM-DD) أو None لو مش تاريخ واضح."""
    text = str(value or "").strip()
    if not text or text == UNKNOWN:
        return None
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(text[:10], fmt).date().isoformat()
        except ValueError:
            continue
    return None


def today_iso() -> str:
    return date.today().isoformat()


def month_of(iso: str) -> str:
    return (iso or "")[:7]
