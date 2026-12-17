"""تطبيع النص العربي/الإنجليزي قبل المطابقة (تشكيل، همزات، أرقام هندية)."""
from __future__ import annotations

import re

_DIACRITICS = re.compile(r"[\u0617-\u061A\u064B-\u0652\u0670\u06D6-\u06ED\u0640]")
_AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
_WS = re.compile(r"\s+")


def normalize(text: str) -> str:
    """نص موحّد للمطابقة: حروف صغيرة، بدون تشكيل، أ/إ/آ = ا، ى = ي، ة = ه."""
    if not text:
        return ""
    t = text.translate(_AR_DIGITS)
    t = _DIACRITICS.sub("", t)
    t = (t.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ٱ", "ا")
           .replace("ى", "ي").replace("ة", "ه").replace("ؤ", "و").replace("ئ", "ي"))
    t = t.replace("ـ", "")
    t = t.lower()
    return _WS.sub(" ", t).strip()


def digits_to_ascii(text: str) -> str:
    return (text or "").translate(_AR_DIGITS)


def clip(text: str, limit: int = 400) -> str:
    text = _WS.sub(" ", (text or "")).strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"
