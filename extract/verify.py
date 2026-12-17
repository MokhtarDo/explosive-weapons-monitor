"""«يتأكد من كل حاجة»: فحص إن لينك المصدر بيرد فعلًا، وتشيك على تماسك البطاقة.
مش بيمنع الواقعة — بيسجّل حالة اللينك في قاعدة البيانات وفي التقارير."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

import requests

log = logging.getLogger(__name__)

UA = {"User-Agent": "Mozilla/5.0 (compatible; ExplosiveMonitor/1.0)"}


def check_url(url: str, timeout: int = 12) -> int:
    """يرجع كود HTTP (0 لو فشل الاتصال)."""
    if not url or not url.startswith("http"):
        return 0
    try:
        resp = requests.head(url, headers=UA, timeout=timeout, allow_redirects=True)
        if resp.status_code in (403, 405, 429):  # مواقع كتير بترفض HEAD
            resp = requests.get(url, headers=UA, timeout=timeout, allow_redirects=True, stream=True)
            resp.close()
        return resp.status_code
    except requests.RequestException:
        return 0


def check_links(records: list[dict], workers: int = 8) -> dict:
    """بيفحص لينكات الوقائع الجديدة وبيحدّث records بـ link_status."""
    urls = [r["url"] for r in records]
    if not urls:
        return {"checked": 0, "ok": 0, "failed": 0}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        codes = list(pool.map(check_url, urls))
    ok = blocked = dead = unreachable = 0
    for rec, code in zip(records, codes):
        rec["link_status"] = code
        if 200 <= code < 400:
            ok += 1
        elif code in (401, 403, 405, 429):
            blocked += 1
        elif code in (404, 410):
            dead += 1
        else:
            unreachable += 1
    failed = len(records) - ok
    log.info("فحص اللينكات: %s سليم، %s محجوب، %s ميت، %s مش رادّ (من %s)",
             ok, blocked, dead, unreachable, len(records))
    return {"checked": len(records), "ok": ok, "failed": failed,
            "blocked": blocked, "dead": dead, "unreachable": unreachable}


def sanity_notes(rec: dict) -> str:
    """ملاحظات تحقق مختصرة تتحط في التقرير (مفيش تخمين، بس توضيح)."""
    notes = []
    if not rec.get("url"):
        notes.append("بدون لينك مصدر")
    if rec.get("country_code") in ("", None):
        notes.append("الدولة غير محددة")
    if rec.get("killed") is None and rec.get("injured") is None:
        notes.append("المصدر مذكرش أرقام ضحايا")
    if rec.get("munition_inferred"):
        notes.append("نوع الذخيرة مستنتج من طريقة الإطلاق")
    return "؛ ".join(notes)
