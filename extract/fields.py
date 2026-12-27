"""استخراج حقول بطاقة الواقعة: الدولة، المكان، الطرف، الذخيرة، طريقة الإطلاق،
القتلى، المصابين، الأثر/التصنيف، والوصف."""
from __future__ import annotations

import html
import re
from datetime import datetime

from .filters import PatternSet, _build_pattern
from .normalize import clip, normalize

# ---------------- أرقام الضحايا (عربي) ----------------
_KILLED_AR = [
    r"مقتل\s+(\d{1,5})",
    r"قتل\s+(\d{1,5})",
    r"قتلوا\s+(\d{1,5})",
    r"مصرع\s+(\d{1,5})",
    r"استشهاد\s+(\d{1,5})",
    r"سقوط\s+(\d{1,5})\s*(?:قتيل|شهيد|قتيلا)",
    r"(\d{1,5})\s*(?:قتيل|قتيلا|قتلى|شهيد|شهداء|وفيات)",
    r"حصيلة\s*(?:الضحايا)?\s*(\d{1,5})",
    r"وفاة\s+(\d{1,5})",
]
_INJURED_AR = [
    r"إصابه\s+(\d{1,5})",
    r"اصابه\s+(\d{1,5})",
    r"إصابة\s+(\d{1,5})",
    r"جرح\s+(\d{1,5})",
    r"(\d{1,5})\s*(?:جريح|جرحى|مصاب|مصابا|إصابات|اصابات)",
]

# ---------------- أرقام الضحايا (إنجليزي) ----------------
_KILLED_EN = [
    r"killed\s+(?:at least\s+)?(\d{1,5})",
    r"(\d{1,5})\s+(?:people\s+)?(?:were\s+)?killed",
    r"(\d{1,5})\s+dead",
    r"death\s+toll\s+(?:of\s+|rises\s+to\s+|climbs\s+to\s+|reaches\s+)?(\d{1,5})",
    r"left\s+(\d{1,5})\s+dead",
    r"killing\s+(\d{1,5})",
]
_INJURED_EN = [
    r"injured\s+(\d{1,5})",
    r"(\d{1,5})\s+(?:people\s+)?(?:were\s+)?injured",
    r"wounded\s+(\d{1,5})",
    r"(\d{1,5})\s+(?:people\s+)?(?:were\s+)?wounded",
    r"injuring\s+(\d{1,5})",
]

# أرقام مكتوبة بالحروف (إنجليزي)
_NUM_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "dozen": 12,
}
_WORD_NOUN = r"(?:[A-Za-z]+\s+){0,3}?"
_KILLED_EN_WORDS = [
    r"(two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\s+" + _WORD_NOUN + r"(?:were\s+)?killed",
    r"killed\s+(two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)",
]
_INJURED_EN_WORDS = [
    r"(two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\s+" + _WORD_NOUN + r"(?:were\s+)?(?:injured|wounded)",
    r"(?:injured|wounded)\s+(two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)",
]

# لو نوع الذخيرة مش مذكور، بنستنتجه من طريقة الإطلاق (وبنعلّم عليه في العمود)
_MUNITION_FROM_DELIVERY = {
    "قصف مدفعي": "قذيفة مدفعية (مستنتجة)",
    "قذائف هاون": "قذيفة هاون (مستنتجة)",
    "غارة جوية": "ذخيرة جوية (مستنتجة)",
    "ضربة جوية": "ذخيرة جوية (مستنتجة)",
    "هجوم بطائرة مسيّرة": "ذخيرة مسيّرة (مستنتجة)",
    "قصف صاروخي": "صاروخ (مستنتج)",
    "تفجير عبوة ناسفة": "عبوة ناسفة (مستنتجة)",
    "قصف بحري": "ذخيرة بحرية (مستنتجة)",
}

_QUAL_KILLED = ["عشرات القتلى", "عشرات الشهداء", "مجزره", "عشرات الضحايا", "dozens killed", "massacre"]
_QUAL_INJURED = ["عشرات الجرحى", "عشرات المصابين", "dozens wounded", "dozens injured"]


def _first_number(patterns: list[str], text: str) -> int | None:
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            try:
                val = int(m.group(1))
            except (TypeError, ValueError):
                continue
            if 0 < val <= 100000:
                return val
    return None


def _first_word_number(patterns: list[str], text: str) -> int | None:
    for pat in patterns:
        m = re.search(pat, text)
        if m and m.group(1) in _NUM_WORDS:
            return _NUM_WORDS[m.group(1)]
    return None


class Extractor:
    def __init__(self, keywords: dict, gazetteer: dict):
        self.parties = PatternSet(keywords.get("parties", []), "pattern", "name_ar")
        self.munitions = PatternSet(keywords.get("munitions", []), "pattern", "name")
        self.delivery = PatternSet(keywords.get("delivery", []), "pattern", "name")
        self.impact_cats = [
            (cat["name"], [_build_pattern(p) for p in cat.get("patterns", [])])
            for cat in keywords.get("impact_categories", [])
        ]
        self.countries = []
        for c in gazetteer.get("countries", []):
            alias_pats = [_build_pattern(a) for a in ([c["ar"], c["en"]] + list(c.get("aliases", [])))]
            city_pats = [(_build_pattern(x["ar"]), x["ar"]) for x in c.get("cities", [])]
            city_pats += [(_build_pattern(x["en"]), x["ar"]) for x in c.get("cities", [])]
            self.countries.append(
                {"code": c["code"], "ar": c["ar"], "en": c["en"], "alias_pats": alias_pats, "city_pats": city_pats}
            )

    # ---------- الدولة والمكان ----------
    def country(self, norm_text: str, hint: str = "", title_norm: str = "") -> tuple[str, str]:
        """يرجع (اسم الدولة بالعربي, كودها). المدن بتغلب اسم الدولة.
        لو العنوان لوحده فيه دولة/مدينة، بنعتمده ونطنّش باقي النص (المصادر بتلوّث)."""
        if title_norm:
            by_title = self._country_score(title_norm, hint)
            if by_title[2] > 0:
                return by_title[0], by_title[1]
        best = self._country_score(norm_text, hint)
        return best[0], best[1]

    def _country_score(self, norm_text: str, hint: str = "") -> tuple[str, str, int]:
        """أعلى دولة بدرجة: مدينة = 4، اسم دولة = 2، تلميح المصدر = 1."""
        hint_norm = normalize(hint or "")
        best = ("", "", 0)
        for c in self.countries:
            score = 0
            if any(p.search(norm_text) for p in c["alias_pats"]):
                score += 2
            if any(p.search(norm_text) for p, _ in c["city_pats"]):
                score += 4
            if hint_norm and (normalize(c["ar"]) in hint_norm or normalize(c["en"]) in hint_norm):
                score += 1
            if score > best[2]:
                best = (c["ar"], c["code"], score)
        return best

    def place(self, norm_text: str, country_code: str) -> str:
        for c in self.countries:
            if c["code"] != country_code:
                continue
            for pat, name in c["city_pats"]:
                if pat.search(norm_text):
                    return name
        for c in self.countries:
            for pat, name in c["city_pats"]:
                if pat.search(norm_text):
                    return name
        return "غير محدد"

    # ---------- باقي الحقول ----------
    def party(self, norm_text: str) -> str:
        return self.parties.first(norm_text) or "غير محدد"

    def munition(self, norm_text: str) -> tuple[str, bool]:
        """(نوع الذخيرة, هل هو مستنتج من طريقة الإطلاق)."""
        explicit = self.munitions.first(norm_text)
        if explicit:
            return explicit, False
        inferred = _MUNITION_FROM_DELIVERY.get(self.delivery.first(norm_text))
        return (inferred, True) if inferred else ("غير محدد", False)

    def delivery_method(self, norm_text: str) -> str:
        return self.delivery.first(norm_text) or "غير محدد"

    def impact(self, norm_text: str) -> str:
        names = [name for name, pats in self.impact_cats if any(p.search(norm_text) for p in pats)]
        return "، ".join(names) if names else "غير محدد"

    def casualties(self, norm_text: str) -> tuple[int | None, int | None, str]:
        """(قتلى, مصابين, ملاحظة). الأرقام بس اللي مكتوبة صريح — مفيش تخمين."""
        killed = _first_number(_KILLED_AR, norm_text)
        if killed is None:
            killed = _first_number(_KILLED_EN, norm_text)
        if killed is None:
            killed = _first_word_number(_KILLED_EN_WORDS, norm_text)
        injured = _first_number(_INJURED_AR, norm_text)
        if injured is None:
            injured = _first_number(_INJURED_EN, norm_text)
        if injured is None:
            injured = _first_word_number(_INJURED_EN_WORDS, norm_text)
        notes = []
        if killed is None and any(k in norm_text for k in _QUAL_KILLED):
            notes.append("المصدر بيقول قتلى بالعشرات من غير رقم")
        if injured is None and any(k in norm_text for k in _QUAL_INJURED):
            notes.append("المصدر بيقول جرحى بالعشرات من غير رقم")
        return killed, injured, "؛ ".join(notes)


def description(title: str, summary: str, limit: int = 420) -> str:
    """وصف مختصر من غير تكرار العنوان."""
    title = " ".join(html.unescape(title or "").split())
    summary = " ".join(html.unescape(summary or "").split())
    body = clip(summary, limit)
    if not body or normalize(body) == normalize(title):
        return clip(title, limit)
    if normalize(title) in normalize(body):
        return body
    return clip(f"{title} — {body}", limit)


def iso_date(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d")
