"""الدورة اليومية: سحب → استخراج → سجل → 3 تقارير (حوادث، صفقات، تجارة غير مشروعة) → تليجرام.

بيستخدم سجلات المشروع الأصلية (IncidentStore و DealStore) وبنّاءات التقارير بتاعته،
وبيستبدل خطوة الموديل باستخراج بكلمات مفتاحية (مفيش مفاتيح مدفوعة على السحابة).
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime

from collectors import gdelt, googlenews, rss
from collectors.base import HttpClient
from extract.fields import Extractor
from extract.links import resolve_many
from extract.verify import check_url

from . import config, fr, news_extract, report_incidents, deals_report
from .config_legacy import (
    DEALS_CSV, GOV_DOMAINS, INCIDENTS_CSV, NEEDS_REVIEW, UN_DOMAINS, UNKNOWN, VERIFIED,
)
from .deals import DealStore
from .incidents import IncidentStore

log = logging.getLogger("allarms")

OFFICIAL_SOURCES = ("un news", "reliefweb", "federal register", "أخبار الأمم المتحدة",
                    "united nations")


def cairo_today() -> str:
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo(config.base_cfg().get("timezone", "Africa/Cairo"))).strftime("%Y-%m-%d")
    except Exception:
        return datetime.now().strftime("%Y-%m-%d")


def _collect(cfg: dict, limit: int = 0) -> tuple[list[dict], list[dict]]:
    client = HttpClient(cfg)
    articles: list[dict] = []
    reports: list[dict] = []
    jobs = [
        ("rss", lambda: rss.collect(client, cfg)),
        ("google_news", lambda: googlenews.collect(client, cfg)),
        ("gdelt", lambda: gdelt.collect(client, cfg)),
    ]
    for name, job in jobs:
        try:
            arts, rep = job()
            articles.extend(arts)
            reports.extend(rep)
            log.info("مصدر %s: %s خبر", name, len(arts))
        except Exception as exc:
            log.exception("مصدر %s وقع: %s", name, exc)
            reports.append({"source": name, "type": name, "status": f"خطأ: {exc}", "count": 0})
    if limit:
        articles = articles[:limit]
    mapping = resolve_many([a["url"] for a in articles][:300])
    for art in articles:
        if mapping.get(art["url"]):
            art["url"] = mapping[art["url"]]
    return articles, reports


def _is_official(record: dict) -> bool:
    name = str(record.get("source_name", "")).lower()
    if any(word in name for word in OFFICIAL_SOURCES):
        return True
    url = str(record.get("source_url", "")).lower()
    return any(domain in url for domain in GOV_DOMAINS + UN_DOMAINS)


def _extractor() -> Extractor:
    return Extractor(config.keywords(), config.gazetteer())


def collect_incidents(report_date: str, limit: int = 0) -> dict:
    """سحب الحوادث وتخزينها، مع قاعدة التحقق: مصدرين مستقلين أو بيان رسمي."""
    cats = config.categories()
    extractor = _extractor()
    store = IncidentStore(INCIDENTS_CSV)
    articles, source_rows = _collect(config.incidents_cfg(), limit)

    candidates = [c for c in (news_extract.incident_record(a, extractor, cats, report_date)
                              for a in articles) if c]
    groups: dict[tuple, list[dict]] = {}
    for cand in candidates:
        key = (cand.get("incident_date"), cand.get("country"), cand.get("place"),
               cand.get("category"))
        groups.setdefault(key, []).append(cand)

    saved = duplicates = 0
    for group in groups.values():
        sources = {c.get("source_name") for c in group if c.get("source_name")}
        official = any(_is_official(c) for c in group)
        first = dict(group[0])
        first["verification"] = VERIFIED if (len(sources) >= 2 or official) else NEEDS_REVIEW
        result = store.add(first)
        if result.get("status") == "saved":
            saved += 1
        else:
            duplicates += 1
    return {"saved": saved, "duplicates": duplicates, "candidates": len(candidates),
            "sources": source_rows, "store": store}


def collect_deals(report_date: str, limit: int = 0) -> dict:
    """إخطارات DSCA الرسمية + أخبار الصفقات والتهريب، بنفس قواعد DealStore."""
    cats = config.categories()
    extractor = _extractor()
    store = DealStore(DEALS_CSV)
    cfg = config.deals_cfg()
    client = HttpClient(cfg)

    saved = duplicates = 0
    fr_items: list[dict] = []
    fr_errors: list[str] = []
    if cfg.get("federal_register", {}).get("enabled", True):
        fr_items, fr_errors = fr.fetch_federal_register(
            client.get,
            per_page=int(cfg["federal_register"].get("per_page", 20)),
            since_days=int(cfg["federal_register"].get("since_days", 60)),
        )
    for item in fr_items:
        record = dict(item["structured"])
        record.update({
            "source_name": "Federal Register (DSCA)",
            "source_url": item["url"],
            "date_collected": report_date,
            "deal_date": item.get("published") or report_date,
            "verification": VERIFIED,   # إخطار رسمي منشور
        })
        if store.add(record).get("status") == "saved":
            saved += 1
        else:
            duplicates += 1

    articles, source_rows = _collect(cfg, limit)
    source_rows.insert(0, {"source": "Federal Register (DSCA)",
                           "status": "تمام" if fr_items else (fr_errors[0] if fr_errors else "لا جديد"),
                           "count": len(fr_items)})
    news = [c for c in (news_extract.deal_record(a, extractor, cats, report_date)
                        for a in articles) if c]
    for cand in news:
        code = 0
        try:
            code = check_url(cand.get("source_url", "")).get("head") or 0
        except Exception:
            code = 0
        cand["verification"] = VERIFIED if 200 <= code < 400 else NEEDS_REVIEW
        if store.add(cand).get("status") == "saved":
            saved += 1
        else:
            duplicates += 1
    return {"saved": saved, "duplicates": duplicates, "candidates": len(news) + len(fr_items),
            "sources": source_rows, "store": store}


def _send_documents(paths: list[str], caption: str) -> list[dict]:
    from report import telegram_notify

    results = []
    if not os.environ.get("TELEGRAM_BOT_TOKEN", "").strip():
        log.warning("TELEGRAM_BOT_TOKEN مش موجود — مفيش إرسال")
        return results
    for path in paths:
        if not path or not os.path.exists(path):
            continue
        info = telegram_notify.send_document_detail(path, caption, token_env="TELEGRAM_BOT_TOKEN")
        results.append({"file": os.path.basename(path), "ok": bool(info.get("ok")),
                        "error": info.get("error", "")})
    return results


def _save_state(report_date: str, payload: dict) -> None:
    try:
        path = config.state_path("last_allarms_sent.json")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        history: list[dict] = []
        if os.path.exists(path):
            try:
                history = json.load(open(path, encoding="utf-8")).get("history", [])
            except ValueError:
                history = []
        entry = {"date": report_date, "at": datetime.now().isoformat(timespec="seconds"), **payload}
        json.dump({"last": entry, "history": (history + [entry])[-40:]},
                  open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    except OSError as exc:
        log.warning("تعذّر حفظ الحالة: %s", exc)


def run(report_date: str | None = None, notify: bool = True, limit: int = 0) -> dict:
    report_date = report_date or cairo_today()
    incidents = collect_incidents(report_date, limit)
    deals = collect_deals(report_date, limit)

    inc_report = report_incidents.build_daily_report(incidents["store"], report_date)
    deals_rep = deals_report.build_daily_deals_report(deals["store"], report_date)
    illicit_rep = deals_report.build_illicit_report(deals["store"], report_date)

    result = {
        "date": report_date,
        "incidents": {k: inc_report.get(k) for k in ("rows", "docx", "pdf", "summary")},
        "deals": {k: deals_rep.get(k) for k in ("rows", "docx", "pdf", "summary")},
        "illicit": {k: illicit_rep.get(k) for k in ("rows", "docx", "pdf", "summary")},
        "saved": {"incidents": incidents["saved"], "deals": deals["saved"]},
        "sent": [],
    }

    if notify:
        captions = _captions(report_date, inc_report, deals_rep, illicit_rep)
        for key, rep in (("incidents", inc_report), ("deals", deals_rep), ("illicit", illicit_rep)):
            files = [p for p in (rep.get("docx"), rep.get("pdf")) if p]
            result["sent"].extend(_send_documents(files, captions[key]))
        _save_state(report_date, {
            "saved": result["saved"],
            "sent": result["sent"],
            "rows": {k: result[k]["rows"] for k in ("incidents", "deals", "illicit")},
        })
    return result


def _captions(report_date: str, inc: dict, deals: dict, illicit: dict) -> dict:
    inc_sum = inc.get("summary") or {}
    deals_sum = deals.get("summary") or {}
    ill_sum = illicit.get("summary") or {}
    return {
        "incidents": (
            f"تقرير حوادث الأسلحة — {report_date}\n"
            f"حوادث اليوم: {inc.get('rows', 0)} (مقبول: {inc_sum.get('accepted', 0)} / "
            f"معلّق: {inc_sum.get('pending', 0)})\n"
            f"قتلى: {inc_sum.get('killed', 0)} — مصابين: {inc_sum.get('injured', 0)}"
        ),
        "deals": (
            f"تقرير صفقات الأسلحة — {report_date}\n"
            f"صفقات اليوم: {deals.get('rows', 0)}\n"
            f"إجمالي القيمة (USD): {deals_sum.get('value_usd', 0):,}"
        ),
        "illicit": (
            f"تقرير تجارة الأسلحة غير المشروعة — {report_date}\n"
            f"عدد الحالات: {illicit.get('rows', 0)}\n"
            f"غير مشروعة في السجل: {ill_sum.get('total', illicit.get('rows', 0))}"
        ),
    }
