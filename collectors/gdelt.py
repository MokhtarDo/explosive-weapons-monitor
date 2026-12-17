"""GDELT DOC 2.0 API — مجاني بدون مفتاح. بيرجع عناوين من آلاف المواقع.
تنبيه: السيرفر بيرفض الطلبات السريعة (429) فبنستخدم فاصل زمني بين كل استعلام."""
from __future__ import annotations

import logging

from .base import HttpClient, article, parse_dt

log = logging.getLogger(__name__)

API = "https://api.gdeltproject.org/api/v2/doc/doc"


def collect(client: HttpClient, cfg: dict) -> tuple[list[dict], list[dict]]:
    hours = cfg.get("report_window_hours", 24)
    g = cfg.get("sources_gdelt", {})
    articles: list[dict] = []
    report: list[dict] = []
    if not g.get("enabled", True):
        return articles, [{"source": "GDELT", "type": "gdelt", "status": "معطّل", "count": 0}]

    blocked = False
    for q in g.get("queries", []):
        if blocked:
            report.append({"source": f"GDELT: {q[:40]}", "type": "gdelt", "status": "اتخطّى (المصدر رافض الطلبات)", "count": 0})
            continue
        params = {
            "query": q,
            "mode": "artlist",
            "format": "json",
            "maxrecords": g.get("max_records", 250),
            "timespan": f"{g.get('timespan_hours', hours)}h",
            "sort": "datedesc",
        }
        resp = client.get(API, params=params)
        if resp is None:
            blocked = True
            report.append({"source": f"GDELT: {q[:40]}", "type": "gdelt", "status": "فشل/تجاوز حد (429) — اتخطّى باقي استعلامات GDELT", "count": 0})
            continue
        try:
            data = resp.json()
        except ValueError:
            # GDELT بيرجع نص تحذير بدل JSON لما الاستعلام غلط
            report.append({"source": f"GDELT: {q[:40]}", "type": "gdelt", "status": "رد غير JSON", "count": 0})
            continue
        rows = data.get("articles", []) or []
        for row in rows:
            articles.append(
                article(
                    source_name=row.get("domain", "GDELT"),
                    source_type="gdelt",
                    title=row.get("title", ""),
                    url=row.get("url", ""),
                    published=parse_dt(row.get("seendate")),
                    summary="",
                    lang=(row.get("language", "ar") or "ar")[:2],
                    country_hint=row.get("sourcecountry", ""),
                )
            )
        report.append({"source": f"GDELT: {q[:40]}", "type": "gdelt", "status": "تمام", "count": len(rows)})
        log.info("GDELT %s: %s خبر", q[:40], len(rows))
    return articles, report
