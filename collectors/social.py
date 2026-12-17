"""مصادر سوشيال مفتوحة: Reddit وBluesky (مجانية بدون مفتاح).
ممكن تترفض من سيرفرات الاستضافة (403) — التطبيق بيكمّل ويسجّل السبب."""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from .base import HttpClient, article

log = logging.getLogger(__name__)


def collect_reddit(client: HttpClient, cfg: dict) -> tuple[list[dict], list[dict]]:
    r = cfg.get("sources_reddit", {})
    articles: list[dict] = []
    report: list[dict] = []
    if not r.get("enabled"):
        return articles, [{"source": "Reddit", "type": "reddit", "status": r.get("note", "معطّل"), "count": 0}]
    for sub in r.get("subreddits", []):
        resp = client.get(f"https://www.reddit.com/r/{sub}/new.json", params={"limit": 100})
        if resp is None:
            report.append({"source": f"Reddit r/{sub}", "type": "reddit", "status": "فشل (403)", "count": 0})
            continue
        try:
            children = resp.json().get("data", {}).get("children", [])
        except ValueError:
            report.append({"source": f"Reddit r/{sub}", "type": "reddit", "status": "رد غير JSON", "count": 0})
            continue
        for c in children:
            d = c.get("data", {})
            articles.append(
                article(
                    source_name=f"Reddit r/{sub}",
                    source_type="reddit",
                    title=d.get("title", ""),
                    url="https://www.reddit.com" + d.get("permalink", ""),
                    published=datetime.fromtimestamp(d.get("created_utc", 0), timezone.utc),
                    summary=(d.get("selftext") or "")[:1500],
                    lang="en",
                )
            )
        report.append({"source": f"Reddit r/{sub}", "type": "reddit", "status": "تمام", "count": len(children)})
    return articles, report


def collect_bluesky(client: HttpClient, cfg: dict) -> tuple[list[dict], list[dict]]:
    b = cfg.get("sources_bluesky", {})
    articles: list[dict] = []
    report: list[dict] = []
    if not b.get("enabled"):
        return articles, [{"source": "Bluesky", "type": "bluesky", "status": "معطّل", "count": 0}]
    api = "https://public.api.bsky.app/xrpc/app.bsky.feed.searchPosts"
    for q in b.get("queries", []):
        resp = client.get(api, params={"q": q, "limit": 50, "sort": "latest"})
        if resp is None:
            report.append({"source": f"Bluesky: {q}", "type": "bluesky", "status": "فشل (403/شبكة)", "count": 0})
            continue
        try:
            posts = resp.json().get("posts", [])
        except ValueError:
            report.append({"source": f"Bluesky: {q}", "type": "bluesky", "status": "رد غير JSON", "count": 0})
            continue
        for p in posts:
            rec = p.get("record", {})
            handle = (p.get("author") or {}).get("handle", "")
            uri = p.get("uri", "")
            rkey = uri.rsplit("/", 1)[-1] if uri else ""
            articles.append(
                article(
                    source_name=f"Bluesky @{handle}",
                    source_type="bluesky",
                    title=(rec.get("text", "") or "")[:180],
                    url=f"https://bsky.app/profile/{handle}/post/{rkey}",
                    summary=(rec.get("text", "") or "")[:1500],
                    lang="en",
                )
            )
        report.append({"source": f"Bluesky: {q}", "type": "bluesky", "status": "تمام", "count": len(posts)})
    return articles, report
