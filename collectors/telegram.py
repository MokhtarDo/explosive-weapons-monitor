"""قنوات تليجرام العامة عبر t.me/s/<channel> — مجاني وبدون حساب.
بترجع آخر رسائل القناة اللي معاينتها العامة مفتوحة."""
from __future__ import annotations

import logging

from bs4 import BeautifulSoup

from .base import HttpClient, article, parse_dt

log = logging.getLogger(__name__)


def collect(client: HttpClient, cfg: dict) -> tuple[list[dict], list[dict]]:
    t = cfg.get("sources_telegram", {})
    articles: list[dict] = []
    report: list[dict] = []
    if not t.get("enabled", True):
        return articles, [{"source": "تليجرام", "type": "telegram", "status": "معطّل", "count": 0}]

    for ch in t.get("channels", []):
        if not ch.get("enabled", True):
            report.append({"source": ch["name"], "type": "telegram", "status": "معاينة الويب مقفولة", "count": 0})
            continue
        url = f"https://t.me/s/{ch['handle']}"
        resp = client.get(url)
        if resp is None:
            report.append({"source": ch["name"], "type": "telegram", "status": "فشل الطلب", "count": 0})
            continue
        soup = BeautifulSoup(resp.text, "lxml")
        blocks = soup.select("div.tgme_widget_message")
        kept = 0
        for block in blocks:
            text_el = block.select_one(".tgme_widget_message_text")
            if text_el is None:
                continue
            text = " ".join(text_el.get_text(" ").split())
            if len(text) < 20:
                continue
            post = block.get("data-post", "")
            link = f"https://t.me/{post}" if post else url
            time_el = block.select_one("time[datetime]")
            articles.append(
                article(
                    source_name=ch["name"],
                    source_type="telegram",
                    title=text[:180],
                    url=link,
                    published=parse_dt(time_el.get("datetime") if time_el else None),
                    summary=text[:1500],
                    lang=ch.get("lang", "ar"),
                )
            )
            kept += 1
        report.append({"source": ch["name"], "type": "telegram", "status": "تمام", "count": kept})
        log.info("Telegram %s: %s رسالة", ch["name"], kept)
    return articles, report
