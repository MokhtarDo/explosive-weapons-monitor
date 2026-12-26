"""دمج المكرر: نفس اللينك، أو نفس اليوم + الدولة + عدد الضحايا + عنوان متشابه."""
from __future__ import annotations

import hashlib
import re
import urllib.parse
from difflib import SequenceMatcher

from .normalize import normalize

_TRACKING = re.compile(r"^(utm_|fbclid|gclid|mc_|ref$|ocid|igshid|yclid|s_cid|spm|xtor)")


def normalize_url(url: str) -> str:
    """لينك نضيف للمقارنة: بدون باراميترات تتبع ولا / زيادة ولا #."""
    if not url:
        return ""
    try:
        p = urllib.parse.urlsplit(url.strip())
    except ValueError:
        return url.strip().lower()
    query = [
        (k, v)
        for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=False)
        if not _TRACKING.match(k.lower())
    ]
    path = p.path.rstrip("/")
    return urllib.parse.urlunsplit(
        (p.scheme.lower(), p.netloc.lower().replace("www.", ""), path,
         urllib.parse.urlencode(query), "")
    )


def url_hash(url: str) -> str:
    return hashlib.sha1(normalize_url(url).encode("utf-8")).hexdigest()


def title_similarity(a: str, b: str) -> float:
    na, nb = normalize(a), normalize(b)
    if not na or not nb:
        return 0.0
    return SequenceMatcher(None, na, nb).ratio()


def is_duplicate(rec: dict, other: dict) -> bool:
    """نفس اللينك = مكرر. أو نفس اليوم والدولة وعدد القتلى وعنوان متشابه."""
    if normalize_url(rec.get("url", "")) == normalize_url(other.get("url", "")):
        return True
    if rec.get("date") != other.get("date"):
        return False
    if rec.get("country_code") != other.get("country_code"):
        return False
    # نفس اليوم ونفس المكان ونفس الأرقام بالحرف = نفس الواقعة من مصدر تاني
    # (زي واقعة الرياض: خمس وكالات بنفس الرقم 24 مصاب)
    if ((rec.get("location") or "") == (other.get("location") or "")
            and rec.get("location") not in (None, "", "غير محدد")
            and (rec.get("killed"), rec.get("injured")) == (other.get("killed"), other.get("injured"))
            and (rec.get("killed") is not None or rec.get("injured") is not None)):
        return True
    if rec.get("killed") != other.get("killed"):
        return False
    return title_similarity(rec.get("title", ""), other.get("title", "")) >= 0.72


def find_duplicate(rec: dict, existing: list[dict]) -> dict | None:
    """بيدوّر على أقرب واقعة موجودة: الأول باللينك، وبعدين بنفس اليوم/الدولة."""
    rh = url_hash(rec.get("url", ""))
    for other in existing:
        if other.get("url_hash") == rh:
            return other
    for other in existing:
        if other.get("date") == rec.get("date") and other.get("country_code") == rec.get("country_code"):
            if is_duplicate(rec, other):
                return other
    return None
