"""استخراج الحوادث والصفقات من الأخبار بكلمات مفتاحية وقواعد ثابتة.

البديل الحر عن الموديل: مشروع محمد بيستخدم Gemini لاستخراج الحقول، وهنا بنستخدم
قواعد نصية (نفس فئات المشروع وقواعده) عشان النظام يشتغل كل يوم على السحابة
من غير أي مفتاح مدفوع. أي خانة مش موجودة في المصدر بتفضل «غير مسجل».
"""
from __future__ import annotations

import re

from extract.fields import description
from extract.normalize import normalize

from .config_legacy import UNKNOWN
from .textutil import normalize_ar


def _load_cats() -> dict:
    from .config import categories
    return categories()


def _match(text: str, items: list[dict]) -> str:
    for item in items:
        if re.search(item["pattern"], text or "", re.I):
            return item["name"]
    return UNKNOWN


def classify_category(text: str, cats: dict) -> str:
    """ترتيب أولوية ثابت: مخلفات حرب ← ضبط وتهريب ← متفجرة ← صغيرة ← تجارة."""
    def hits(cat_key: str) -> int:
        for cat in cats.get("categories", []):
            if cat["key"] == cat_key:
                return sum(1 for p in cat.get("patterns", []) if re.search(p, text or "", re.I))
        return 0

    seizure_strong = re.search("ضبط|صادرت|مصادرة|تهريب|مهرب|seized|seizure|smuggl|traffick",
                               text or "", re.I)
    order = ["remnants", "explosive", "small_arms", "trafficking", "trade"]
    if seizure_strong:
        order = ["remnants", "trafficking", "explosive", "small_arms", "trade"]
    for key in order:
        if hits(key):
            for cat in cats.get("categories", []):
                if cat["key"] == key:
                    return cat["ar"]
    return UNKNOWN


def weapon_type(text: str, cats: dict) -> str:
    return _match(text, cats.get("weapon_terms", []))


def party(text: str, cats: dict) -> str:
    return _match(text, cats.get("parties", []))


def target(text: str, cats: dict) -> str:
    return _match(text, cats.get("targets", []))


def case_type(text: str, cats: dict) -> str:
    return _match(text, cats.get("case_types", []))


def quantity(text: str, cats: dict) -> str:
    units = cats.get("quantity_units", "")
    if not units:
        return UNKNOWN
    m = re.search(r"(\d[\d.,]*)\s*(?:%s)\b" % units, text or "", re.I)
    if m:
        return m.group(0).strip()
    m = re.search(r"(?:%s)\s*[:\-]?\s*(\d[\d.,]*)" % units, text or "", re.I)
    if m:
        return m.group(0).strip()
    return UNKNOWN


def has_incident_signal(text: str, cats: dict) -> bool:
    return any(re.search(p, text or "", re.I) for p in cats.get("incident_signal", []))


def is_civilian(text: str, cats: dict) -> bool:
    return any(re.search(p, text or "", re.I) for p in cats.get("civilian_terms", []))


def _civilian_numbers(text: str) -> tuple[int | None, int | None]:
    """أرقام المدنيين لو المصدر قالها صريح («مقتل 5 مدنيين»)."""
    killed = injured = None
    m = re.search(r"(?:مقتل|قتل|killed)\s*(\d{1,4})\s*(?:مدني|مدنيين|civilians?)", text, re.I)
    if m:
        killed = int(m.group(1))
    m = re.search(r"(?:إصابة|اصابة|جرح|injured|wounded)\s*(\d{1,4})\s*(?:مدني|مدنيين|civilians?)",
                  text, re.I)
    if m:
        injured = int(m.group(1))
    return killed, injured


def _clean(text: str) -> str:
    """شيل HTML والمسافات الزايدة (ملخصات RSS بتبقى فيها وسوم)."""
    import html as _html
    value = re.sub(r"<[^>]+>", " ", str(text or ""))
    value = _html.unescape(value)
    return re.sub(r"\s+", " ", value).strip()


def _weapon_in_title(title: str, cats: dict) -> bool:
    """لازم إشارة سلاح/هجوم في العنوان نفسه — بيمنع الأخبار العامة اللي بقتل بس."""
    for term in cats.get("weapon_terms", []):
        if term["name"] == "أسلحة (نوع غير محدد)":
            continue
        if re.search(term["pattern"], title or "", re.I):
            return True
    attack = ("غارة|قصف|ضربة|إطلاق نار|انفجار|تفجير|هجوم|اعتراض|إسقاط|"
              "airstrike|strike|shelling|shooting|explosion|blast|attack|fired")
    return bool(re.search(attack, title or "", re.I))


def incident_record(article: dict, extractor, cats: dict, report_date: str) -> dict | None:
    """يحوّل خبر لحقل صف في سجل الحوادث (بالأعمدة اللي المشروع بيستخدمها)."""
    title = _clean(article.get("title", ""))
    summary = _clean(article.get("summary", ""))
    text = f"{title} {summary}"
    if not has_incident_signal(text, cats):
        return None
    if not _weapon_in_title(title, cats):
        return None   # مش حادثة سلاح موثقة في العنوان
    category = classify_category(text, cats)
    if category == UNKNOWN:
        return None
    if weapon_type(text, cats) == UNKNOWN and category == "أسلحة صغيرة":
        pass  # أخبار إطلاق النار من غير اسم سلاح محدد مقبولة كأسلحة صغيرة
    norm = normalize(text)
    country, code = extractor.country(norm, article.get("country_hint", ""), normalize(title))
    place = extractor.place(norm, code) if code else UNKNOWN
    killed, injured, _note = extractor.casualties(norm)
    civ_k, civ_i = _civilian_numbers(text)
    return {
        "incident_date": (article.get("published") or "")[:10] or report_date,
        "country": country or UNKNOWN,
        "place": place or UNKNOWN,
        "weapon_type": weapon_type(text, cats),
        "party": party(text, cats),
        "target": target(text, cats),
        "detonation_method": UNKNOWN,
        "health_impact": UNKNOWN,
        "education_impact": UNKNOWN,
        "aid_impact": UNKNOWN,
        "access_impact": UNKNOWN,
        "case_type": case_type(text, cats),
        "killed": killed if killed is not None else UNKNOWN,
        "injured": injured if injured is not None else UNKNOWN,
        "civilian_killed": civ_k if civ_k is not None else UNKNOWN,
        "civilian_injured": civ_i if civ_i is not None else UNKNOWN,
        "source_name": article.get("source_name", ""),
        "source_url": article.get("url", ""),
        "category": category,
        "description": description(title, summary, 320),
        "date_collected": report_date,
    }


def _countries_in(text: str, extractor) -> list[str]:
    norm = normalize(text)
    found: list[tuple[int, str]] = []
    for country in extractor.countries:
        for pat in country["alias_pats"]:
            m = pat.search(norm)
            if m:
                found.append((m.start(), country["ar"]))
                break
    found.sort()
    out: list[str] = []
    for _, name in found:
        if name not in out:
            out.append(name)
    return out


def deal_record(article: dict, extractor, cats: dict, report_date: str) -> dict | None:
    """يحوّل خبر صفقة/نقل/تهريب لصف في سجل الصفقات (القواعد بتكمل في DealStore)."""
    title = _clean(article.get("title", ""))
    summary = _clean(article.get("summary", ""))
    text = f"{title} {summary}"
    norm = normalize_ar(text)
    keywords = "|".join(cats.get("deal_keywords", []))
    verbs = "|".join(cats.get("deal_transfer_verbs", []))
    systems = "|".join(cats.get("deal_system_terms", []))
    if not re.search(keywords, text, re.I) and not re.search(keywords, norm, re.I):
        return None
    if not re.search(verbs, text, re.I) and not re.search(verbs, norm, re.I):
        return None
    if not re.search(systems, text, re.I) and not re.search(systems, norm, re.I):
        return None

    countries = _countries_in(text, extractor)
    seller = buyer = UNKNOWN
    if len(countries) >= 2:
        seller, buyer = countries[0], countries[-1]
    elif len(countries) == 1:
        buyer = countries[0]

    weapon = _match(text, cats.get("deal_system_terms_named", [])) if cats.get(
        "deal_system_terms_named") else UNKNOWN
    if weapon == UNKNOWN:
        m = re.search(r"([A-Z][A-Za-z0-9\-]{1,12}(?:\s+[A-Z][A-Za-z0-9\-]{1,12}){0,3})\s+"
                      r"(?:fighter|jet|helicopter|missile|system|tank|drone|aircraft)", text)
        weapon = m.group(1).strip() if m else weapon_type(text, cats)

    return {
        "deal_date": (article.get("published") or "")[:10] or report_date,
        "seller": seller,
        "buyer": buyer,
        "weapon_system": weapon,
        "quantity": quantity(text, cats),
        "value_as_stated": UNKNOWN,
        "status": UNKNOWN,
        "legality": UNKNOWN,
        "legality_reason": UNKNOWN,
        "evidence_type": UNKNOWN,
        "note": description(title, summary, 400),
        "source_name": article.get("source_name", ""),
        "source_url": article.get("url", ""),
        "date_collected": report_date,
        "doc_type": UNKNOWN,
        "exhibition": UNKNOWN,
    }
