"""ReliefWeb API v2 — مجاني، بس لازم appname موافَق عليه (مجاني كمان).
اطلبه من https://apidoc.reliefweb.int/#appname وحطه في سر الريبو RELIEFWEB_APPNAME.
من غير appname الـAPI بيرفض بـ403، والتطبيق بيكمّل عادي ويسجّل السبب."""
from __future__ import annotations

import logging
import os

from .base import HttpClient, article, parse_dt

log = logging.getLogger(__name__)

API = "https://api.reliefweb.int/v2/reports"


def collect(client: HttpClient, cfg: dict) -> tuple[list[dict], list[dict]]:
    r = cfg.get("sources_reliefweb", {})
    articles: list[dict] = []
    report: list[dict] = []
    if not r.get("enabled", True):
        return articles, [{"source": "ReliefWeb", "type": "reliefweb", "status": "معطّل", "count": 0}]

    appname = os.environ.get(r.get("appname_env", "RELIEFWEB_APPNAME"), "").strip()
    if not appname:
        report.append(
            {
                "source": "ReliefWeb",
                "type": "reliefweb",
                "status": "محتاج appname (مش موجود في الأسرار) — اتخطّى",
                "count": 0,
            }
        )
        return articles, report

    for q in r.get("queries", []):
        params = {
            "appname": appname,
            "limit": r.get("limit", 100),
            "preset": "latest",
            "query[value]": q,
            "query[operator]": "OR",
            "sort[]": "date.created:desc",
            "fields[include][]": ["title", "url", "date.created", "body", "source.name", "country.name"],
        }
        resp = client.get(API, params=params)
        if resp is None:
            report.append({"source": f"ReliefWeb: {q[:30]}", "type": "reliefweb", "status": "فشل (403/شبكة)", "count": 0})
            continue
        try:
            data = resp.json().get("data", [])
        except ValueError:
            report.append({"source": f"ReliefWeb: {q[:30]}", "type": "reliefweb", "status": "رد غير JSON", "count": 0})
            continue
        for row in data:
            f = row.get("fields", {})
            sources = ", ".join(s.get("name", "") for s in f.get("source", []) or [])
            countries = ", ".join(c.get("name", "") for c in f.get("country", []) or [])
            articles.append(
                article(
                    source_name=f"ReliefWeb/{sources}" if sources else "ReliefWeb",
                    source_type="reliefweb",
                    title=f.get("title", ""),
                    url=f.get("url", ""),
                    published=parse_dt((f.get("date") or {}).get("created")),
                    summary=(f.get("body", "") or "")[:2000],
                    lang="en",
                    country_hint=countries,
                )
            )
        report.append({"source": f"ReliefWeb: {q[:30]}", "type": "reliefweb", "status": "تمام", "count": len(data)})
        log.info("ReliefWeb %s: %s تقرير", q[:30], len(data))
    return articles, report
