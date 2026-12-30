"""تأكيد الواقعة من نص مصدرها (مش من اللينك بس).

بيقارن بطاقة الواقعة (التاريخ/الدولة/المكان/الطرف/الذخيرة/الأرقام) بمحتوى صفحة المصدر،
وبيرجّع قرار: verified (مطابقة) / corrected (اتصلّحت من المصدر) / needs_review (محتاجة مراجعة).
مبدأ: مفيش تخمين. أي حاجة المصدر ما قالهاش بتتشال، وأي حاجة مش متأكدين منها بتتعلّم للمراجعة.
"""
from __future__ import annotations

import os
import re
from concurrent.futures import ThreadPoolExecutor

import requests

UA = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ar,en-US;q=0.9,en;q=0.8",
    "Cache-Control": "no-cache",
    "Upgrade-Insecure-Requests": "1",
}
AR_MONTHS = {
    "يناير": 1, "فبراير": 2, "مارس": 3, "أبريل": 4, "ابريل": 4, "مايو": 5, "يونيو": 6,
    "يوليو": 7, "أغسطس": 8, "اغسطس": 8, "سبتمبر": 9, "أكتوبر": 10, "اكتوبر": 10,
    "نوفمبر": 11, "ديسمبر": 12,
}
EN_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7,
    "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8, "sep": 9,
    "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}
_TAG = re.compile(r"<[^>]+>")
_SCRIPT = re.compile(r"<(script|style|noscript)[^>]*>.*?</\1>", re.S | re.I)
_WS = re.compile(r"\s+")


def html_to_text(raw: str) -> str:
    body = _SCRIPT.sub(" ", raw)
    body = re.sub(r"<br\s*/?>", " ", body, flags=re.I)
    body = _TAG.sub(" ", body)
    body = (body.replace("&nbsp;", " ").replace("&amp;", "&").replace("&quot;", '"')
                .replace("&lt;", "<").replace("&gt;", ">").replace("&#39;", "'"))
    return _WS.sub(" ", body).strip()


_META = [
    re.compile(r'<meta[^>]+(?:property|name)=["\'](?:og:description|description|twitter:description)["\'][^>]+content=["\']([^"\']{10,})["\']', re.I),
    re.compile(r'<meta[^>]+content=["\']([^"\']{10,})["\'][^>]+(?:property|name)=["\'](?:og:description|description|twitter:description)["\']', re.I),
]
_PUB = re.compile(r'<meta[^>]+(?:property|name|itemprop)=["\'](?:article:published_time|datePublished|pubdate|publish-date|date)["\'][^>]+content=["\']([^"\']+)["\']', re.I)
_JSONLD = re.compile(r'"datePublished"\s*:\s*"([^"]+)"')


def fetch_text(url: str, timeout: int = 20) -> dict:
    """{status, text, published} — النص بيجمع المتن + وصف الميتا + عنوان الصفحة."""
    out = {"status": 0, "text": "", "published": ""}
    if not url or not url.startswith("http"):
        return out
    try:
        resp = requests.get(url, headers=UA, timeout=timeout, allow_redirects=True)
    except requests.RequestException:
        return out
    out["status"] = resp.status_code
    ctype = (resp.headers.get("content-type") or "").lower()
    if not ("html" in ctype or "xml" in ctype or not ctype):
        return out
    raw = resp.text
    art = re.search(r"<article[^>]*>(.*?)</article>", raw, re.S | re.I)
    main = re.search(r'<div[^>]+(?:class|id)=["\'][^"\']*(?:article-body|post-content|entry-content|story-body)[^"\']*["\'][^>]*>(.*?)</div>', raw, re.S | re.I)
    body = (art.group(1) if art else (main.group(1) if main else raw))
    parts = [html_to_text(body), html_to_text(raw)]
    for rx in _META:
        parts += [html_to_text(m.group(1)) for m in rx.finditer(raw)]
    title = re.search(r"<title[^>]*>(.*?)</title>", raw, re.S | re.I)
    if title:
        parts.append(html_to_text(title.group(1)))
    pub = _PUB.search(raw) or _JSONLD.search(raw)
    if pub:
        out["published"] = pub.group(1)
    out["text"] = _WS.sub(" ", " ".join(p for p in parts if p)).strip()
    return out


SYNONYMS = {
    "صاروخ": ["صاروخ", "صواريخ", "صاروخي", "missile", "rocket"],
    "طائرة مسيّرة": ["مسيّرة", "مسيرة", "درون", "طائرة بدون طيار", "drone", "uav"],
    "طائرة مسيرة": ["مسيّرة", "مسيرة", "درون", "طائرة بدون طيار", "drone", "uav"],
    "قذيفة مدفعية": ["مدفعية", "قذيفة", "قذائف", "قصف مدفعي", "artillery", "shell"],
    "قذيفة": ["قذيفة", "قذائف", "shell"],
    "ذخيرة عنقودية": ["عنقودية", "cluster"],
    "صاروخ (غير محدد النوع)": ["صاروخ", "صواريخ", "missile", "rocket"],
    "قنبلة": ["قنبلة", "قنابل", "bomb"],
    "غارة": ["غارة", "غارات", "airstrike", "air strike", "raid"],
    "هاون": ["هاون", "mortar"],
    "عبوة ناسفة": ["عبوة ناسفة", "عبوات ناسفة", "ied", "explosive device"],
}


def _mentions(text: str, term: str) -> bool:
    """هل الكلمة (أو مرادفها/جذرها) مذكورة في النص؟"""
    if not term:
        return False
    low = text.lower()
    if term.lower() in low:
        return True
    for syn in SYNONYMS.get(term, []):
        if syn.lower() in low:
            return True
    # جذر تقريبي: نشيل آخر حرف/حرفين (لبنان -> لبناني، إسرائيل -> إسرائيلي)
    stem = term.rstrip("ةيىأإ")[:-1] if len(term) >= 5 else ""
    if stem and len(stem) >= 3 and stem in low:
        return True
    return False


def _digits(text: str) -> str:
    """توحيد الأرقام العربية-الهندية للاتينية."""
    return text.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789"))


def _date_in_text(date: str, text: str, published_at: str = "") -> bool:
    """هل تاريخ الواقعة مذكور في المصدر؟ (أو قال «أمس» والنشر بعدها بيوم)."""
    if not date:
        return False
    try:
        y, m, d = (int(x) for x in date.split("-"))
    except ValueError:
        return False
    t = _digits(text)
    month_ar = [k for k, v in AR_MONTHS.items() if v == m and k in ("يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر")]
    patterns = [
        rf"{d}\s*[/\-\.]\s*{m}\s*[/\-\.]\s*{y}", rf"{y}\s*[/\-]\s*{m:02d}\s*[/\-]\s*{d:02d}",
        rf"{d}\s*[/\-]\s*{m}\b",
    ]
    for mp in month_ar:
        patterns += [rf"{d}\s+{mp}", rf"{mp}\s+{d}\b"]
    for mp in [k for k, v in EN_MONTHS.items() if v == m]:
        patterns += [rf"{d}\s+{mp}\.?(?![a-z])", rf"(?<![a-z]){mp}\.?\s+{d}(?!\d)"]
    if any(re.search(p, t, re.I) for p in patterns):
        return True
    # «أمس» أو «أول أمس» مع تاريخ نشر مطابق
    if published_at:
        try:
            pub = published_at[:10]
            py, pm, pd = (int(x) for x in pub.split("-"))
        except ValueError:
            return False
        from datetime import date as _d, timedelta
        gap = (_d(py, pm, pd) - _d(y, m, d)).days
        if gap == 1 and re.search(r"أمس|امس|yesterday", t, re.I):
            return True
        if gap == 2 and re.search(r"أول أمس|اول امس", t, re.I):
            return True
    return False


def _country_ok(rec: dict, text: str, gaz: dict) -> tuple[bool, list[str]]:
    code = (rec.get("country_code") or "").strip()
    if not code:
        return True, []
    entry = gaz.get(code) or {}
    names = [entry.get("ar", ""), entry.get("en", "")] + list(entry.get("aliases") or [])
    names = [n for n in names if n and len(n) > 2]
    for n in names:
        if _mentions(text, n):
            return True, []
    return False, [f"الدولة «{rec.get('country')}» مش مذكورة في نص المصدر"]


_ALIAS_CACHE: dict | None = None


def _place_aliases() -> dict:
    """أسماء لاتينية للمدن من gazetteer (مدن + place_aliases) لمطابقة المصادر الإنجليزية."""
    global _ALIAS_CACHE
    if _ALIAS_CACHE is not None:
        return _ALIAS_CACHE
    out: dict = {}
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "config", "gazetteer.yml")
    try:
        import yaml
        with open(path, encoding="utf-8") as fh:
            data = yaml.safe_load(fh) or {}
    except (OSError, ValueError):
        data = {}
    for country in data.get("countries") or []:
        for city in country.get("cities") or []:
            ar, en = (city or {}).get("ar"), (city or {}).get("en")
            if ar and en:
                bucket = out.setdefault(ar, [])
                if en not in bucket:
                    bucket.append(en)
    for ar, names in (data.get("place_aliases") or {}).items():
        bucket = out.setdefault(ar, [])
        for name in names or []:
            if name not in bucket:
                bucket.append(name)
    _ALIAS_CACHE = out
    return out


def _place_ok(rec: dict, text: str) -> tuple[bool, list[str]]:
    loc = (rec.get("location") or "").strip()
    if not loc or loc in ("غير محدد", "-"):
        return True, []
    if _mentions(text, loc):
        return True, []
    # المصدر الإنجليزي بيكتب الاسم لاتيني — نجرّب الأسماء الموثقة في gazetteer
    for alias in _place_aliases().get(loc, []):
        if _mentions(text, alias):
            return True, []
    # نجرب أطول كلمة في اسم المكان
    words = sorted([w for w in re.split(r"[\s/،,]+", loc) if len(w) > 3], key=len, reverse=True)
    for w in words:
        if _mentions(text, w):
            return True, []
    return False, [f"المكان «{loc}» مش مذكور في نص المصدر"]


def _party_ok(rec: dict, text: str) -> tuple[bool, list[str]]:
    party = (rec.get("party") or "").strip()
    if not party or party in ("غير محدد", "-"):
        return True, []
    main = re.split(r"[(/]", party)[0].strip()
    if main and _mentions(text, main):
        return True, []
    words = [w for w in re.split(r"\s+", main) if len(w) > 3]
    for w in words:
        if _mentions(text, w):
            return True, []
    return False, [f"الطرف «{party}» مش مذكور في نص المصدر"]


def _munition_ok(rec: dict, text: str) -> tuple[bool, list[str]]:
    mun = (rec.get("munition") or "").strip()
    if not mun or mun in ("غير محدد", "-") or rec.get("munition_inferred"):
        return True, []
    if _mentions(text, mun):
        return True, []
    main = re.split(r"[(/]", mun)[0].strip()
    if main and _mentions(text, main):
        return True, []
    for w in [w for w in re.split(r"\s+", main) if len(w) > 3]:
        if _mentions(text, w):
            return True, []
    return False, [f"نوع الذخيرة «{mun}» مش مذكور في نص المصدر"]


CUMULATIVE_MARKERS = ["منذ", "خلال", "إجمالي", "اجمالي", "الحصيلة", "حصيلة", "حصيله",
                      "على مدار", "ضمن عملية", "عملية «", "تراكمي", "total", "since",
                      "in the past", "over the past"]


def _is_cumulative_toll(text: str, value) -> bool:
    """هل الرقم ده حصيلة تراكمية (عملية/فترة) مش واقعة واحدة؟"""
    if value in (None, "", "-"):
        return False
    num = str(int(value))
    for sentence in re.split(r"[.!؟\n]+", _digits(text)):
        if not re.search(rf"(?<!\d){num}(?!\d)", sentence):
            continue
        low = sentence.strip()
        if any(m in low for m in CUMULATIVE_MARKERS):
            return True
    return False


_VALUE_WORDS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six",
                7: "seven", 8: "eight", 9: "nine", 10: "ten", 11: "eleven", 12: "twelve"}


def _number_ok(value, text: str) -> bool:
    if value in (None, "", "-"):
        return True
    t = _digits(text)
    if re.search(rf"(?<!\d){int(value)}(?!\d)", t) is not None:
        return True
    # الرقم ممكن يكون مكتوب بالحروف (two women killed) — نقبله لو الكلمة موجودة في النص
    word = _VALUE_WORDS.get(int(value))
    return bool(word and re.search(rf"\b{word}\b", text, re.I))


HARM_TERMS = ["قتل", "قتلى", "قتيل", "قتيلا", "شهيد", "شهداء", "مصاب", "مصابين", "إصاب", "اصاب",
              "جرح", "جريح", "جرحى", "وفاة", "وفيات", "مصرع", "دمار", "تدمير", "دُمّر",
              "أضرار", "اضرار", "تضرر", "انهيار", "انهدم", "احتراق", "حريق", "نسف", "هدم",
              "kill", "dead", "death", "injured", "wounded", "casualt", "destroy", "damag",
              "razed", "flattened", "burnt", "burned"]


def _has_harm(rec: dict) -> bool:
    """هل المصدر بيذكر ضرر فعلي (قتلى/مصابين/تدمير) مش مجرد كلام؟"""
    if rec.get("killed") is not None or rec.get("injured") is not None:
        return True
    text = f"{rec.get('impact') or ''} {rec.get('title') or ''} {rec.get('description') or ''}"
    text = text.replace("المصدر مذكرش", "").lower()
    if not text.strip():
        return False
    return _has_any(text, HARM_TERMS)


WEAPON_TERMS = ["قصف", "غارة", "غارات", "صاروخ", "صواريخ", "مدفعية", "قذيفة", "قذائف", "مسيّرة",
                "مسيرة", "درون", "ذخيرة", "عبوة ناسفة", "قنبلة", "هاون", "انفجار",
                "airstrike", "air strike", "shelling", "missile", "rocket", "drone", "artillery",
                "explosive", "munition", "bomb", "ordnance"]
IMPACT_TERMS = ["قتل", "قتلى", "قتيل", "شهيد", "شهداء", "مصاب", "مصابين", "جرحى", "جريح", "إصابات",
                "اصابات", "دمار", "تدمير", "أضرار", "اضرار", "هجوم", "هجمات", "استهداف", "استهدف",
                "killed", "dead", "injured", "wounded", "casualties", "damage", "destroyed",
                "attacked", "attack", "strike", "struck", "hit", "shelled", "bombed", "targeted"]


def _has_any(text: str, terms: list[str]) -> bool:
    low = text.lower()
    return any(t.lower() in low for t in terms)


def _parse_page_date(raw: str) -> str:
    """تاريخ نشر الصفحة بصيغة YYYY-MM-DD (بيتعامل مع أرقام عربية)."""
    if not raw:
        return ""
    t = _digits(raw.strip())
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", t)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    m = re.match(r"(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})", t)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{y}-{mo:02d}-{d:02d}"
    return ""


def _mention_any(text: str, value: str) -> bool:
    """هل القيمة (أو مرادفها/جذرها) مذكورة في النص؟"""
    if not value or value in ("غير محدد", "-"):
        return True
    if _mentions(text, value):
        return True
    for w in [w for w in re.split(r"[\s/(),،]+", value) if len(w) > 3]:
        if _mentions(text, w):
            return True
    return False


def _dates_str(text: str, year: int) -> set:
    """نفس _dates_in_text بس بترجع نصوص ISO للمقارنة."""
    return {f"{t[0]}-{t[1]:02d}-{t[2]:02d}" for t in _dates_in_text(text, year)}


def _dates_in_text(text: str, year: int) -> set:
    """كل التواريخ المذكورة في النص."""
    t = _digits(text)
    found = set()
    for m in re.finditer(r"(\d{1,2})\s*[/\-.]\s*(\d{1,2})\s*[/\-.]\s*(\d{4})", t):
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            found.add((y, mo, d))
    for m in re.finditer(r"(\d{4})-(\d{2})-(\d{2})", t):
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            found.add((y, mo, d))
    for name, mo in AR_MONTHS.items():
        for m in re.finditer(rf"(\d{{1,2}})\s+{name}", t):
            d = int(m.group(1))
            if 1 <= d <= 31:
                found.add((year, mo, d))
    for name, mo in EN_MONTHS.items():
        if len(name) < 4:
            continue
        for m in re.finditer(rf"(\d{{1,2}})\s+{name}", t, re.I):
            d = int(m.group(1))
            if 1 <= d <= 31:
                found.add((year, mo, d))
        for m in re.finditer(rf"(?<![a-z]){name}\.?\s+(\d{{1,2}})(?!\d)", t, re.I):
            d = int(m.group(1))
            if 1 <= d <= 31:
                found.add((year, mo, d))
    # الأشهر المختصرة (Dec / Dec. / Sep)
    for name, mo in EN_MONTHS.items():
        if len(name) >= 4:
            continue
        for m in re.finditer(rf"(?<![a-z])(\d{{1,2}})\s+{name}\.?(?![a-z])", t, re.I):
            d = int(m.group(1))
            if 1 <= d <= 31:
                found.add((year, mo, d))
        for m in re.finditer(rf"(?<![a-z]){name}\.?\s+(\d{{1,2}})(?!\d)", t, re.I):
            d = int(m.group(1))
            if 1 <= d <= 31:
                found.add((year, mo, d))
    return found


def _verify_from_snippet(rec: dict, status: int) -> dict:
    """المصدر رفض الطلب (403/429/5xx): بنفحص البطاقة على ملخص المصدر اللي عندنا،
    ونعلّمها source_blocked بدل needs_review — عشان أرقام حقيقية ما تختفيش من العدادات."""
    snippet = " ".join(str(rec.get(k) or "") for k in ("title", "description", "summary", "snippet"))
    snippet = snippet.strip()
    code_note = f"المصدر رفض الطلب (كود {status}) — الصف متبني على ملخص المصدر مش على الصفحة"
    if len(snippet) < 40:
        return {"status": "needs_review",
                "issues": [f"المصدر مش رادّ (كود {status}) ومفيش ملخص كافي للمطابقة"],
                "corrections": {}}
    if not _has_any(snippet, WEAPON_TERMS) or not _has_any(snippet, IMPACT_TERMS):
        return {"status": "needs_review",
                "issues": [f"المصدر مش رادّ (كود {status}) والملخص مش فيه سلاح/أثر واضح"],
                "corrections": {}}
    # من غير أرقام ضحايا مفيش حاجة بتضيع من العدادات — الصف يفضل للمراجعة
    if rec.get("killed") in (None, "", "-") and rec.get("injured") in (None, "", "-"):
        return {"status": "needs_review",
                "issues": [f"المصدر مش رادّ (كود {status}) ومفيش أرقام ضحايا في الملخص — مش محسوب"],
                "corrections": {}}
    # الدولة/المكان لازم يكونوا في الملخص، وإلا البطاقة مش متطابقة مع الخبر
    country = str(rec.get("country") or "")
    place = str(rec.get("location") or "")
    if country and country not in ("غير محدد",) and country not in snippet:
        if place in (None, "", "غير محدد") or place not in snippet:
            return {"status": "needs_review",
                    "issues": [f"المصدر مش رادّ (كود {status}) والدولة/المكان مش في ملخص المصدر"],
                    "corrections": {}}
    if not _has_harm(rec):
        return {"status": "no_harm",
                "issues": [f"المصدر مش رادّ (كود {status}) ومفيش ضرر فعلي في الملخص — مش واقعة"],
                "corrections": {}}
    issues = [code_note]
    corrections: dict = {}
    for key, label in (("killed", "القتلى"), ("injured", "المصابين")):
        val = rec.get(key)
        if val in (None, "", "-"):
            continue
        if _is_cumulative_toll(snippet, val):
            corrections[key] = None
            issues.append(f"عدد {label} {val} حصيلة تراكمية (عملية/فترة) مش واقعة واحدة — اتشال")
        elif not _number_ok(val, snippet):
            corrections[key] = None
            issues.append(f"عدد {label} {val} مش في ملخص المصدر — اتشال")
    return {"status": "source_blocked", "issues": issues, "corrections": corrections}


def verify(rec: dict, text: str, status: int, gaz: dict, published: str = "",
           filters=None) -> dict:
    """قرار التأكيد لواقعة واحدة: مطابقة البطاقة لنص المصدر."""
    issues: list[str] = []
    corrections: dict = {}
    if status == 0 or status >= 500 or status in (403, 429, 401, 405):
        return _verify_from_snippet(rec, status)
    if status in (404, 410):
        return {"status": "removed", "issues": [f"صفحة المصدر مش موجودة (كود {status})"], "corrections": {}}
    # لينك جوجل الوسيط ما ينفعش يبقى صف معتمد — لازم يتحوّل للينك الناشر الأول
    if "news.google.com" in (rec.get("url") or ""):
        return {"status": "needs_review",
                "issues": ["لينك جوجل الوسيط ما اتحوّلش للينك الناشر — مش صف معتمد"],
                "corrections": {}}
    low_head = text[:600].lower()
    blocked_markers = ("captcha", "are you a robot", "enable javascript", "javascript is disabled",
                       "access denied", "just a moment", "cloudflare", "cf-browser-verification",
                       "تحقق من أنك لست روبوت", "طلبك مشبوه")
    if len(text) < 300 or any(m in low_head for m in blocked_markers):
        return {"status": "needs_review", "issues": ["نص المصدر قصير/محجوب — مش قادر أطابق"], "corrections": {}}

    # 1) هل الخبر أصلًا عن سلاح متفجر وأثره؟
    head = f"{rec.get('title', '')} {text[:1500]}"
    if len(text) > 1200 and (not _has_any(head, WEAPON_TERMS) or not _has_any(head, IMPACT_TERMS)):
        return {"status": "removed", "issues": ["الخبر مش عن واقعة سلاح متفجر (مفيش سلاح/أثر في نص المصدر)"],
                "corrections": {}}

    # 1ب) إعادة نشر: لينك فيه سنة قديمة => محتاجة مراجعة
    import re as _re
    old_year = _re.search(r"/(20(?:1\d|2[0-5]))[/-]", rec.get("url", ""))
    if old_year:
        return {"status": "needs_review",
                "issues": [f"لينك المقال فيه سنة قديمة ({old_year.group(1)}) — إعادة نشر، محتاجة مراجعة"],
                "corrections": {}}

    # 2) التاريخ: نصحّح من تاريخ نشر الصفحة، ونقارن بأي تاريخ مذكور في النص
    page_date = _parse_page_date(published)
    rec_date = (rec.get("date") or "")[:10]
    try:
        y, mo, d = (int(x) for x in rec_date.split("-"))
    except ValueError:
        y, mo, d = 0, 0, 0
    dates = _dates_in_text(text, y or 2026)
    date_note = ""
    date_ok = True
    cand = ""
    # تاريخ الواقعة من نص الخبر: أقرب تاريخ كامل لتاريخ النشر (مش أقدم تاريخ)
    if dates and rec_date:
        from datetime import date as _d

        def _dist(t):
            try:
                return abs((_d(t[0], t[1], t[2]) - _d(y, mo, d)).days)
            except ValueError:
                return 99999
        near = min(dates, key=_dist)
        near_s = f"{near[0]}-{near[1]:02d}-{near[2]:02d}"
        # التصحيح للأقدم بس، وممنوع نرجّع الواقعة لتاريخ النشر
        if near_s != rec_date and near_s < rec_date and _dist(near) <= 120 and near_s[:4] == rec_date[:4]:
            # لازم التاريخ يبقى مذكور في أول النص (متن الخبر) مش في الفوتر
            head_txt = text[:1500]
            if near_s in _dates_str(head_txt, y):
                cand = near_s
    if (y, mo, d) in dates:
        cand = ""
    elif page_date and rec_date and page_date != rec_date:
        cand = page_date
    elif dates and not page_date:
        t = sorted(dates)[-1]
        cand = f"{t[0]}-{t[1]:02d}-{t[2]:02d}"
    if cand and rec_date:
        try:
            from datetime import date as _date
            dd = abs((_date(*[int(x) for x in cand.split("-")]) - _date(y, mo, d)).days)
        except ValueError:
            dd = 999
        if dd <= 5:
            corrections["date"] = cand
            issues.append(f"التاريخ اتصحّح من المصدر: {rec_date} -> {cand}")
        elif cand[:4] != rec_date[:4]:
            return {"status": "removed",
                    "issues": [f"خبر قديم من سنة {cand[:4]} — مش من سنة التقرير ({cand})"],
                    "corrections": {}}
        else:
            corrections["date"] = cand
            issues.append(f"واقعة قديمة رجعت بتاريخها الأصلي: {rec_date} -> {cand}")
    if not dates and not cand:
        date_note = "التاريخ من تاريخ نشر الخبر (المصدر مذكرش تاريخ الواقعة في النص)"

    # 3) الحقول
    c_ok, c_iss = _country_ok(rec, text, gaz)
    p_ok, p_iss = _place_ok(rec, text)
    y_ok, y_iss = _party_ok(rec, text)
    m_ok, m_iss = _munition_ok(rec, text)

    # 4) الأرقام: الرقم اللي مش في نص المصدر بيتشال
    if rec.get("killed") is not None and _is_cumulative_toll(text, rec["killed"]):
        corrections["killed"] = None
        issues.append(f"عدد القتلى {rec['killed']} حصيلة تراكمية (عملية/فترة) مش واقعة واحدة — اتشال")
    elif rec.get("killed") is not None and not _number_ok(rec["killed"], text):
        corrections["killed"] = None
        issues.append(f"عدد القتلى {rec['killed']} مش في نص المصدر — اتشال")
    if rec.get("injured") is not None and _is_cumulative_toll(text, rec["injured"]):
        corrections["injured"] = None
        issues.append(f"عدد المصابين {rec['injured']} حصيلة تراكمية (عملية/فترة) مش واقعة واحدة — اتشال")
    elif rec.get("injured") is not None and not _number_ok(rec["injured"], text):
        corrections["injured"] = None
        issues.append(f"عدد المصابين {rec['injured']} مش في نص المصدر — اتشال")

    if not _has_harm(rec):
        return {"status": "no_harm",
                "issues": ["المصدر مش بيذكر ضرر فعلي (قتلى/مصابين/تدمير) — تصريح/إعلان مش واقعة"],
                "corrections": corrections}

    hard = (not c_ok) or (not p_ok) or (not y_ok) or (not date_ok)
    if hard:
        issues += c_iss + p_iss + y_iss
        return {"status": "needs_review", "issues": issues, "corrections": corrections}
    if corrections:
        return {"status": "corrected", "issues": issues, "corrections": corrections}
    if not m_ok:
        issues += m_iss
        return {"status": "needs_review", "issues": issues, "corrections": {}}
    if date_note:
        issues.append(date_note)
    return {"status": "verified", "issues": issues, "corrections": {}}


def verify_many(records: list[dict], gaz: dict, workers: int = 8, filters=None) -> list[dict]:
    """بيفحص كل الوقائع على التوازي وبيرجّع نتيجة لكل واحدة."""
    def one(rec: dict) -> dict:
        page = fetch_text(rec.get("url", ""))
        out = verify(rec, page["text"], page["status"], gaz, page["published"], filters)
        out["id"] = rec.get("id")
        out["http"] = page["status"]
        out["chars"] = len(page["text"])
        return out

    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(one, records))
