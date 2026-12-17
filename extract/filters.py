"""فلترة الخبر: لازم كلمة سلاح متفجر + كلمة أثر مدني/منطقة مأهولة."""
from __future__ import annotations

import re

from .normalize import normalize

# حروف عربية + بادئات شائعة (ال، و، ب، ل، ف، ك) عشان "القصف" تتطابق مع "قصف"
# من غير ما نطابق "مغارة" مع "غارة".
_AR_PREFIX = r"(?:وال|بال|فال|كال|ال|و|ف|ب|ل|ك)?"
_AR_LETTER = r"\u0621-\u064A\u0660-\u0669"



def _build_pattern(word: str) -> re.Pattern:
    """يبني نمط مطابقة: كلمة واحدة أو أكثر، مع سماح ببادئة عربية قبل كل كلمة."""
    w = normalize(word)
    if re.search(r"[a-z]", w):
        return re.compile(r"(?<![a-z0-9])" + r"\s+".join(re.escape(p) for p in w.split()) + r"(?![a-z0-9])")
    parts = [re.escape(p) for p in w.split() if p]
    body = (r"\s+" + _AR_PREFIX).join(parts)
    # لاحقة عربية معروفة بس، وبعدها لازم ما يكونش فيه حرف عربي
    # (عشان "بير" ما تطابقش "بيروت"، لكن "سوق" تطابق "سوقا")
    suffix = r"(?:ات|ين|ون|ان|ها|هم|هما|نا|كم|ه|ا|ي)?"
    return re.compile(
        r"(?<![" + _AR_LETTER + r"])" + _AR_PREFIX + body + suffix + r"(?![" + _AR_LETTER + r"])"
    )


class KeywordSet:
    """مجموعة كلمات مفتاحية مع مطابقة تحترم حدود الكلمة العربية والإنجليزية."""

    def __init__(self, words: list[str]):
        self.patterns: list[tuple[re.Pattern, str]] = []
        for word in words:
            w = normalize(word)
            if not w:
                continue
            self.patterns.append((_build_pattern(word), word))

    def find(self, norm_text: str) -> list[str]:
        return [orig for pat, orig in self.patterns if pat.search(norm_text)]

    def has(self, norm_text: str) -> bool:
        return any(pat.search(norm_text) for pat, _ in self.patterns)


class PatternSet:
    """قوائم (pattern, name): أول تطابق بيكسب، وممكن نرجع كل التطابقات."""

    def __init__(self, entries: list[dict], key_pattern: str = "pattern", key_name: str = "name_ar"):
        self.items: list[tuple[re.Pattern, str]] = []
        for e in entries:
            w = normalize(e.get(key_pattern, ""))
            if not w:
                continue
            self.items.append((_build_pattern(w), e.get(key_name) or e.get("name") or e.get(key_pattern)))

    def first(self, norm_text: str) -> str:
        for pat, name in self.items:
            if pat.search(norm_text):
                return name
        return ""

    def all(self, norm_text: str) -> list[str]:
        seen, out = set(), []
        for pat, name in self.items:
            if name not in seen and pat.search(norm_text):
                seen.add(name)
                out.append(name)
        return out


class Filters:
    def __init__(self, keywords: dict, config: dict):
        self.weapons = KeywordSet(keywords.get("weapons", []))
        self.impact = KeywordSet(keywords.get("impact", []))
        self.exclude = KeywordSet(keywords.get("exclude", []))
        fcfg = config.get("filters", {})
        self.require_weapon = fcfg.get("require_weapon", True)
        self.require_impact = fcfg.get("require_impact", True)
        self.min_title_len = fcfg.get("min_title_len", 12)

    def check(self, title: str, summary: str) -> dict:
        """يرجع {ok, reason, weapon_hits, impact_hits}."""
        text = normalize(f"{title} {summary}")
        if len((title or "").strip()) < self.min_title_len:
            return {"ok": False, "reason": "عنوان قصير جدًا", "weapon_hits": [], "impact_hits": []}
        if self.exclude.has(text):
            return {"ok": False, "reason": "نوع محتوى مستبعد (تحليل/رأي/رياضة)", "weapon_hits": [], "impact_hits": []}
        w_hits = self.weapons.find(text)
        i_hits = self.impact.find(text)
        if self.require_weapon and not w_hits:
            return {"ok": False, "reason": "مفيش كلمة سلاح متفجر", "weapon_hits": [], "impact_hits": i_hits}
        if self.require_impact and not i_hits:
            return {"ok": False, "reason": "مفيش كلمة أثر مدني/منطقة مأهولة", "weapon_hits": w_hits, "impact_hits": []}
        return {"ok": True, "reason": "", "weapon_hits": w_hits, "impact_hits": i_hits}
