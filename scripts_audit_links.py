"""مراجعة كل لينك مصدر في قاعدة البيانات: يفتح؟ صفحة خبر حقيقية؟ مكرر؟"""
from __future__ import annotations

import json
import re
import sqlite3
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

import requests

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
      "Accept-Language": "ar,en;q=0.8"}

GENERIC_PATHS = ("", "/", "/index.html", "/home", "/search", "/ar", "/en")


def classify(url: str) -> dict:
    out = {"url": url, "status": 0, "final": "", "kind": "unknown", "note": ""}
    if not url or not re.match(r"^https?://", url):
        out["kind"] = "غير صالح (مش http/https)"
        return out
    parts = urlsplit(url)
    if not parts.netloc or "." not in parts.netloc:
        out["kind"] = "لينك ناقص"
        return out
    try:
        r = requests.get(url, headers=UA, timeout=20, allow_redirects=True, stream=True)
        out["status"] = r.status_code
        out["final"] = r.url
        r.close()
    except requests.RequestException as exc:
        out["kind"] = "فشل اتصال"
        out["note"] = str(exc)[:80]
        return out
    final_parts = urlsplit(out["final"])
    if out["status"] in (404, 410):
        out["kind"] = "لينك ميت (404/410)"
    elif out["status"] in (401, 403, 429):
        out["kind"] = "محجوب عن الفحص (403/429) — ممكن يفتح عند المستخدم"
    elif out["status"] >= 400:
        out["kind"] = f"خطأ HTTP {out['status']}"
    elif final_parts.path in GENERIC_PATHS and not final_parts.query:
        out["kind"] = "لينك عام (صفحة رئيسية)"
    elif "/search" in final_parts.path or final_parts.path.endswith("/search"):
        out["kind"] = "صفحة بحث"
    else:
        out["kind"] = "سليم"
    if "news.google.com" in parts.netloc:
        out["note"] = "لينك وسيط من أخبار جوجل"
    return out


def main() -> int:
    db = sys.argv[1] if len(sys.argv) > 1 else "data/incidents.db"
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT id, url, source_name, title FROM incidents").fetchall()
    print(f"عدد الوقائع: {len(rows)}")
    urls = [r["url"] for r in rows]
    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(classify, urls))
    kinds = Counter(r["kind"] for r in results)
    print("تصنيف اللينكات:")
    for k, v in kinds.most_common():
        print(f"  {v:>4}  {k}")
    dup = Counter(urls)
    dups = {u: c for u, c in dup.items() if c > 1}
    print(f"لينكات مكررة على أكتر من واقعة: {len(dups)}")
    hosts = Counter(urlsplit(u).netloc for u in urls if u)
    print("أعلى النطاقات:", hosts.most_common(6))
    bad = [r for r in results if r["kind"] not in ("سليم", "محجوب عن الفحص (403/429) — ممكن يفتح عند المستخدم")]
    print(f"\nلينكات مش سليمة: {len(bad)}")
    for r in bad[:10]:
        print("  -", r["kind"], "|", r["url"][:110])
    with open("/tmp/link_audit.json", "w", encoding="utf-8") as fh:
        json.dump(results, fh, ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
