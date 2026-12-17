"""تنظيف وتحقق لينكات المصادر.

أهم وظيفة هنا: تحويل لينك «أخبار جوجل» الوسيط للينك المقال الأصلي عند الناشر،
لأن المستخدم بيلاقي لينكات جوجل غلط أو بتفتح صفحة وسيطة.
"""
from __future__ import annotations

import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor

import requests

log = logging.getLogger(__name__)

UA = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept-Language": "ar,en;q=0.8",
}
_BATCH = "https://news.google.com/_/DotsSplashUi/data/batchexecute"


def is_google_news(url: str) -> bool:
    return "news.google.com" in (url or "")


def resolve_google_news(url: str, timeout: int = 20) -> str:
    """بيرجع لينك المقال الأصلي، أو '' لو فشل التحويل."""
    try:
        page = requests.get(url, headers=UA, timeout=timeout)
        html = page.text
        sig = re.search(r'data-n-a-sg="([^"]+)"', html)
        ts = re.search(r'data-n-a-ts="([^"]+)"', html)
        if not (sig and ts):
            return ""
        article_id = url.split("/articles/")[1].split("?")[0]
        inner = json.dumps([
            "garturlreq",
            [["X", "X", ["X", "X"], None, None, 1, 1, "US:en", None, 1, None, None, None, None, None, 0, 1],
             "X", "X", 1, [1, 1, 1], 1, 1, None, 0, 0, None, 0],
            article_id, ts.group(1), sig.group(1),
        ])
        payload = [[["Fbv4je", inner]]]
        resp = requests.post(
            _BATCH,
            headers={**UA, "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"},
            data={"f.req": json.dumps(payload)},
            timeout=timeout,
        )
        m = re.search(r'\[\\"garturlres\\",\\"(https?:[^"\\]+)', resp.text)
        if m:
            return m.group(1).encode().decode("unicode_escape")
    except (requests.RequestException, IndexError, ValueError) as exc:
        log.debug("فشل تحويل لينك جوجل: %s (%s)", url[:60], exc)
    return ""


def resolve_many(urls: list[str], workers: int = 6) -> dict[str, str]:
    """بيحوّل مجموعة لينكات جوجل بالتوازي. بيرجع {اللينك الأصلي: اللينك المحوّل}."""
    todo = [u for u in dict.fromkeys(urls) if is_google_news(u)]
    if not todo:
        return {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        resolved = list(pool.map(resolve_google_news, todo))
    out = {u: r for u, r in zip(todo, resolved) if r}
    log.info("تحويل لينكات جوجل: نجح %s من %s", len(out), len(todo))
    return out
