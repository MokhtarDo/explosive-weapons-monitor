"""سحب إخطارات بيع الأسلحة الرسمية (DSCA) من السجل الفيدرالي الأمريكي.

منقول بمنطقه من مشروع محمد (deals_collector.py): نفس قراءة الإخطار 36(b)
ونفس تمييز إخطارات التحديث 36(b)(5)(C) اللي ملهاش قيمة جديدة.
"""
from __future__ import annotations

import html as html_lib
import re
import time
from datetime import date, timedelta

from .config_legacy import (
    ASSESS_RESPONSIBLE, ASSESS_SRC_SOURCE, ATT_NONE, DEAL_CONGRESS, DIVERSION_UNKNOWN,
    EVIDENCE_OFFICIAL, FEDERAL_REGISTER_API, LEGAL, UNKNOWN,
)
from .deals import normalize_buyer_type
from .incidents import normalize_ar


def html_to_text(markup: str) -> str:
    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", markup or "")
    text = re.sub(r"(?i)<br\s*/?>|</p>|</pre>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    return html_lib.unescape(text)


def clean(text: str) -> str:
    return " ".join(str(text or "").split())


def parse_fr_notice(raw_text: str) -> dict:
    """يقرا نص إخطار DSCA ويرجّع حقول الصفقة (المشتري، القيمة، المنظومة...)."""
    text = html_to_text(raw_text)
    out = {
        "buyer": UNKNOWN,
        "buyer_type": UNKNOWN,
        "seller": "الولايات المتحدة (DSCA / وزارة الدفاع)",
        "weapon_system": UNKNOWN,
        "quantity": UNKNOWN,
        "value_amount": UNKNOWN,
        "currency": UNKNOWN,
        "value_as_stated": UNKNOWN,
        "status": DEAL_CONGRESS,
        "legality": LEGAL,
        "legality_reason": UNKNOWN,
        "evidence_type": EVIDENCE_OFFICIAL,
        "note": UNKNOWN,
        "assessment": ASSESS_RESPONSIBLE,
        "att_basis": ATT_NONE,
        "assessment_reason": "إخطار رسمي معلن للكونجرس الأمريكي (36(b))",
        "assessment_source": ASSESS_SRC_SOURCE,
        "diversion": DIVERSION_UNKNOWN,
        "diversion_detail": UNKNOWN,
        "end_user": UNKNOWN,
        "end_user_type": UNKNOWN,
    }

    purchaser = re.search(r"Prospective Purchaser:\s*(.+)", text)
    if not purchaser:
        purchaser = re.search(r"\(i\)\s*Purchaser:\s*(.+)", text)
    if purchaser:
        buyer = clean(purchaser.group(1))
        out["buyer"] = buyer
        out["buyer_type"] = normalize_buyer_type(buyer)

    total = re.search(r"TOTAL[.\s]*\$?\s*([\d][\d,\.]*)\s*(thousand|million|billion|trillion)?",
                      text, re.I)
    if total:
        number = total.group(1).replace(",", "")
        scale_word = (total.group(2) or "").lower()
        scale = {"thousand": 1_000, "million": 1_000_000,
                 "billion": 1_000_000_000, "trillion": 1_000_000_000_000}.get(scale_word, 1)
        try:
            amount = int(round(float(number) * scale))
        except ValueError:
            amount = None
        if amount is not None:
            out["value_amount"] = str(amount)
            out["currency"] = "USD"
            out["value_as_stated"] = f"${number} {scale_word}".strip()

    description = ""
    desc = re.search(r"\(iii\)\s*Description(?: and Quantity)?[^:]{0,120}:\s*(.*?)"
                     r"(?=\(iv\)\s|\(v\)\s+[A-Z]|\(vi\)|\Z)", text, re.S | re.I)
    if desc:
        description = clean(desc.group(1))[:1500]
        description = re.sub(r"^The following non-MDE items will be included:\s*", "",
                             description, flags=re.I)

    low = text.lower()
    upgrade = "enhancement or upgrade" in low or "36(b)(5)" in low or "36 (b)(5)" in low

    system = ""
    if description:
        if upgrade:
            system = description
        else:
            mde = re.search(r"Major Defense Equipment\*?\s*\(MDE\)\s*:?\s*(.*?)(?:Non-MDE|\Z)",
                            description, re.S | re.I)
            if mde:
                candidate = clean(mde.group(1))
                head = normalize_ar(candidate)[:40]
                if candidate and not head.startswith(("none", "associated")):
                    system = candidate
            if not system:
                non_mde = re.search(r"Non-MDE\s*:\s*(.*)$", description, re.S | re.I)
                if non_mde:
                    system = clean(non_mde.group(1))
            if not system:
                system = description
    if system:
        system = re.sub(r"^The following non-MDE items will be included:\s*", "", system, flags=re.I)
        out["weapon_system"] = system[:400]
    if description:
        out["note"] = description[:400]

    if upgrade:
        out["value_amount"] = UNKNOWN
        out["value_as_stated"] = UNKNOWN
        out["currency"] = UNKNOWN
        out["note"] = ("تقرير رفع حساسية/تحديث تكنولوجيا لإخطار سابق (36(b)(5)(C)). "
                       + (description[:300] if description else "")).strip()
    elif "amendment" in low:
        out["note"] = ("تعديل على إخطار سابق. "
                       + (out["note"] if out["note"] != UNKNOWN else "")).strip()

    transmittal = re.search(r"Transmittal No\.?\s*([A-Z0-9\-]+)", text)
    if transmittal and out["note"] == UNKNOWN:
        out["note"] = f"إخطار رقم {transmittal.group(1)}"
    return out


def fetch_federal_register(http_get, per_page: int = 10, since_days: int = 60) -> tuple[list[dict], list[str]]:
    """إخطارات DSCA من السجل الفيدرالي (نص منظم، مفيش موديل)."""
    items, errors = [], []
    start = (date.today() - timedelta(days=since_days)).isoformat()
    url = FEDERAL_REGISTER_API.format(per_page=per_page) + f"&conditions%5Bpublication_date%5D%5Bgte%5D={start}"
    try:
        response = http_get(url)
        if getattr(response, "status_code", 200) != 200:
            return [], [f"Federal Register: HTTP {response.status_code}"]
        payload = response.json()
    except Exception as exc:
        return [], [f"Federal Register: {type(exc).__name__}"]

    for index, doc in enumerate(payload.get("results", [])[:per_page]):
        if index:
            time.sleep(2.0)  # السجل الفيدرالي بيرفض الطلبات المتلاحقة (429)
        html_url = doc.get("html_url") or ""
        if not html_url:
            continue
        raw_text = ""
        raw_url = doc.get("raw_text_url")
        for attempt in (1, 2, 3):
            if not raw_url:
                break
            try:
                raw_response = http_get(raw_url)
                if getattr(raw_response, "status_code", 200) == 200:
                    raw_text = raw_response.text
                    break
                errors.append(f"Federal Register ({doc.get('document_number', '')}): "
                              f"HTTP {raw_response.status_code}")
            except Exception as exc:
                errors.append(f"Federal Register ({doc.get('document_number', '')}): "
                              f"{type(exc).__name__}")
            time.sleep(2.0 * attempt)
        if not raw_text:
            continue
        parsed = parse_fr_notice(raw_text)
        title = f"إخطار بيع أسلحة أمريكي — {parsed.get('buyer', UNKNOWN)}"
        items.append({
            "title": title,
            "summary": clean(parsed.get("note", ""))[:700],
            "url": html_url,
            "published": (doc.get("publication_date") or "")[:10],
            "source": "Federal Register (DSCA)",
            "lang": "en",
            "structured": {**parsed, "title": title},
            "note_excerpt": clean(parsed.get("note", ""))[:700],
        })
    return items, errors
