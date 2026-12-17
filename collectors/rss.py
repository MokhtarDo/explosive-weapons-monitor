"""سحب RSS/Atom من وكالات الأنباء. بدون مكتبات زيادة: xml.etree بيدبّر كل الأشكال."""
from __future__ import annotations

import logging
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

from .base import HttpClient, article, parse_dt

log = logging.getLogger(__name__)


def _localname(tag: str) -> str:
    return tag.split("}", 1)[-1].lower()


def _text(el) -> str:
    return " ".join("".join(el.itertext()).split())


def parse_feed(xml_bytes: bytes) -> list[dict]:
    """يرجع [{title, link, summary, published}] من RSS 2.0 أو Atom أو RDF."""
    out: list[dict] = []
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        log.warning("XML غير صالح: %s", exc)
        return out

    for node in root.iter():
        if _localname(node.tag) not in ("item", "entry"):
            continue
        title = link = summary = published = ""
        for child in node:
            name = _localname(child.tag)
            if name == "title":
                title = _text(child)
            elif name == "link":
                href = child.get("href")
                if href:
                    link = href
                elif _text(child).startswith("http"):
                    link = _text(child)
            elif name in ("description", "summary", "content"):
                if not summary:
                    summary = _text(child)
            elif name in ("pubdate", "published", "updated", "date"):
                if not published:
                    published = _text(child)
        if title and link:
            out.append(
                {
                    "title": title,
                    "link": link,
                    "summary": summary[:2000],
                    "published": published,
                }
            )
    return out


def collect(client: HttpClient, cfg: dict) -> tuple[list[dict], list[dict]]:
    """يرجع (أخبار, تقرير حالة لكل مصدر)."""
    hours = cfg.get("report_window_hours", 24)
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours + 6)
    articles: list[dict] = []
    report: list[dict] = []

    for feed in cfg.get("sources_rss", []):
        if not feed.get("enabled", True):
            report.append({"source": feed["name"], "type": "rss", "status": "معطّل", "count": 0})
            continue
        resp = client.get(feed["url"])
        if resp is None:
            report.append(
                {
                    "source": feed["name"],
                    "type": "rss",
                    "status": feed.get("note", "فشل الطلب (محجوب/غير متاح)"),
                    "count": 0,
                }
            )
            continue
        items = parse_feed(resp.content)
        kept = 0
        for it in items:
            dt = parse_dt(it["published"])
            if dt and dt < cutoff:
                continue
            articles.append(
                article(
                    source_name=feed["name"],
                    source_type="rss",
                    title=it["title"],
                    url=it["link"],
                    published=dt,
                    summary=it["summary"],
                    lang=feed.get("lang", "ar"),
                )
            )
            kept += 1
        report.append({"source": feed["name"], "type": "rss", "status": "تمام", "count": kept})
        log.info("RSS %s: %s خبر", feed["name"], kept)
    return articles, report
