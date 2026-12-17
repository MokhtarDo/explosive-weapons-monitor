"""أدوات مشتركة للسحب: طلبات HTTP بسيطة مع إعادة محاولة وفاصل زمني لكل موقع."""
from __future__ import annotations

import html
import logging
import time
import urllib.parse
from datetime import datetime, timezone

import requests

log = logging.getLogger(__name__)


class HttpClient:
    """عميل HTTP واحد بيتشارك بين كل المصادر: retries + rate limit لكل host."""

    def __init__(self, cfg: dict):
        h = cfg.get("http", {})
        self.timeout = h.get("timeout", 30)
        self.retries = h.get("retries", 3)
        self.backoff = h.get("backoff_seconds", 4)
        self.min_interval = h.get("min_interval_per_host", 2.0)
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": h.get("user_agent", "ExplosiveMonitor/1.0"),
                "Accept-Language": "ar,en;q=0.8",
            }
        )
        self._last_hit: dict[str, float] = {}

    def _wait(self, url: str) -> None:
        host = urllib.parse.urlparse(url).netloc
        last = self._last_hit.get(host)
        if last is not None:
            delta = time.monotonic() - last
            if delta < self.min_interval:
                time.sleep(self.min_interval - delta)
        self._last_hit[host] = time.monotonic()

    def get(self, url: str, params: dict | None = None, headers: dict | None = None):
        """يرجع requests.Response أو None لو فشل. بيرمي استثناء فقط للأخطاء غير المتوقعة."""
        last_err = None
        for attempt in range(1, self.retries + 1):
            self._wait(url)
            try:
                resp = self.session.get(
                    url, params=params, headers=headers, timeout=self.timeout
                )
                if resp.status_code == 200:
                    return resp
                # 403/404/410 مش هتتحسن بإعادة المحاولة
                if resp.status_code in (401, 403, 404, 410):
                    log.warning("HTTP %s (بدون إعادة محاولة): %s", resp.status_code, url)
                    return None
                last_err = f"HTTP {resp.status_code}"
                log.warning("HTTP %s محاولة %s/%s: %s", resp.status_code, attempt, self.retries, url)
            except requests.RequestException as exc:  # شبكة/مهلة
                last_err = str(exc)
                log.warning("خطأ شبكة محاولة %s/%s: %s (%s)", attempt, self.retries, url, exc)
            if attempt < self.retries:
                time.sleep(self.backoff * attempt)
        log.error("فشل نهائي (%s): %s", last_err, url)
        return None


def article(
    *,
    source_name: str,
    source_type: str,
    title: str,
    url: str,
    published: datetime | None = None,
    summary: str = "",
    lang: str = "ar",
    country_hint: str = "",
) -> dict:
    """شكل الخبر الموحّد اللي كل المصادر بترجعه."""
    return {
        "source_name": source_name,
        "source_type": source_type,
        "title": " ".join(html.unescape(title or "").split()),
        "url": (url or "").strip(),
        "published": (published or datetime.now(timezone.utc)).isoformat(),
        "summary": " ".join(html.unescape(summary or "").split()),
        "lang": lang,
        "country_hint": country_hint,
    }


def parse_dt(value: str | None) -> datetime | None:
    """محاولة قراءة تواريخ بأشكال مختلفة (RFC822 / ISO / GDELT)."""
    if not value:
        return None
    value = value.strip()
    # GDELT: 20261217T153000Z
    if len(value) == 16 and value[8] == "T":
        try:
            return datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    # RFC 822 (RSS)
    for fmt in ("%a, %d %b %Y %H:%M:%S %z", "%a, %d %b %Y %H:%M:%S %Z", "%Y-%m-%dT%H:%M:%S%z",
                "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(value, fmt)
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    try:  # ISO مع كسور ثانية
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None
