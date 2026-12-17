"""عمود «الأثر» بنص المصدر بالحرف.

مفيش تصنيف من عندنا: بنلاقي الجملة اللي المصدر قال فيها الأثر وناخدها زي ما هي.
لو المصدر مذكرش أثر، بيرجع نص فاضي (والتقرير بيكتب «المصدر مذكرش»).
"""
from __future__ import annotations

import re

IMPACT_WORDS = [
    "مساكن", "منازل", "منزل", "بيوت", "سكنية", "أحياء سكنية", "حي سكني",
    "مستشفى", "مستشفيات", "مستوصف", "مركز صحي", "صحة", "طبي", "إسعاف",
    "مدرسة", "مدارس", "تعليم", "جامعة", "طلاب",
    "مياه", "شبكة المياه", "بئر", "آبار", "كهرباء", "محطة كهرباء", "شبكة الكهرباء",
    "مخيم", "مخيمات", "نازحين", "نازحون", "لاجئين", "مأوى", "إيواء",
    "سوق", "أسواق", "محل", "محلات", "مخبز", "مخابز",
    "مسجد", "جوامع", "كنيسة",
    "طريق", "جسر", "جسور", "محطة", "ميناء", "مطار", "مصنع", "مصانع", "مزرعة", "مزارع",
    "بنية تحتية", "خطوط الكهرباء", "الاتصالات", "شبكة الاتصالات",
    "مساعدات", "مساعدات إنسانية", "قافلة", "معيشة", "مصادر عيش", "أرزاق", "عمل",
    "ذخائر غير منفجرة", "مخلفات حرب", "ألغام",
    "أضرار", "دمار", "تدمير", "تهديم", "قصف", "حريق",
    "hospital", "school", "residential", "water", "shelter", "market", "aid",
    "infrastructure", "power", "electricity", "damaged", "destroyed", "flattened",
    "displaced", "clinic", "mosque", "bridge", "road", "factory", "farm",
]

_SPLIT = re.compile(r"(?<=[.!؟\n])\s+|؛|،\s(?=[A-Za-z])")


def impact_quote(text: str, max_len: int = 150) -> str:
    """أقرب جملة من نص المصدر فيها ذكر للأثر — بالنص الحرفي."""
    if not text:
        return ""
    text = re.sub(r"\s+", " ", text).strip()
    for chunk in re.split(r"[.!؟\n]+|(?<=[؛])", text):
        chunk = chunk.strip(" -–—|")
        if len(chunk) < 12:
            continue
        low = chunk.lower()
        if any(w in low for w in IMPACT_WORDS):
            if len(chunk) <= max_len:
                return chunk
            # نقص حوالين الكلمة الأولى اللي لقيناها
            for w in IMPACT_WORDS:
                i = low.find(w)
                if i >= 0:
                    start = max(0, i - 60)
                    return chunk[start:start + max_len].strip()
            return chunk[:max_len].strip()
    return ""
