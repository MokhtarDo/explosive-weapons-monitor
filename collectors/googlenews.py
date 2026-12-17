"""أخبار جوجل (RSS) — مجانية وبتجمع عناوين من مئات المواقع.
ملاحظة: اللينك بيبقى لينك جوجل نيوز اللي بيوصّل للخبر الأصلي."""
from __future__ import annotations

import logging
import re
import urllib.parse

from .base import HttpClient, article
from .rss import parse_feed

log = logging.getLogger(__name__)

BASE = "https://news.google.com/rss/search"


def collect(client: HttpClient, cfg: dict) -> tuple[list[dict], list[dict]]:
    g = cfg.get("sources_googlenews", {})
    articles: list[dict] = []
    report: list[dict] = []
    if not g.get("enabled", True):
        return articles, [{"source": "Google News", "type": "googlenews", "status": "معطّل", "count": 0}]

    for item in g.get("queries", []):
        params = {
            "q": item["q"],
            "hl": item.get("hl", g.get("hl", "ar")),
            "gl": item.get("gl", g.get("gl", "EG")),
            "ceid": item.get("ceid", g.get("ceid", "EG:ar")),
        }
        url = BASE + "?" + urllib.parse.urlencode(params)
        resp = client.get(url)
        if resp is None:
            report.append({"source": f"جوجل: {item['name']}", "type": "googlenews", "status": "فشل/تجاوز حد (429)", "count": 0})
            continue
        rows = parse_feed(resp.content)
        for row in rows:
            # العنوان في جوجل نيوز بيبقى: "العنوان - اسم الموقع"
            title = row["title"]
            outlet = ""
            if " - " in title:
                title, outlet = title.rsplit(" - ", 1)
            # وصف أخبار جوجل فيه HTML واسم الموقع — بنشيلهم عشان ما يلوّثوش استخراج الدولة
            clean = re.sub(r"<[^>]+>", " ", row.get("summary") or "")
            clean = re.sub(r"\s+", " ", clean).strip()
            if outlet.strip():
                clean = clean.replace(outlet.strip(), " ")
            clean = re.sub(r"\s+", " ", clean).strip()
            articles.append(
                article(
                    source_name=outlet.strip() or "Google News",
                    source_type="googlenews",
                    title=re.sub(r"\s+", " ", title).strip(),
                    url=row["link"],
                    summary=clean[:1200],
                    lang=params["hl"],
                )
            )
        report.append({"source": f"جوجل: {item['name']}", "type": "googlenews", "status": "تمام", "count": len(rows)})
        log.info("GoogleNews %s: %s خبر", item["name"], len(rows))
    return articles, report
