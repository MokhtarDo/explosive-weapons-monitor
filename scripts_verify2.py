"""مراجعة تانية أوسع: المصدر المحجوب بيتأكد من أرشيف Wayback، والاستنتاجات بتتشال مش الواقعة."""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from collections import Counter

import requests
import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from extract.verify_incident import (  # noqa: E402
    _dates_in_text, _has_any, _mention_any, _number_ok, _parse_page_date,
    fetch_text, html_to_text, WEAPON_TERMS, IMPACT_TERMS, UA,
)

ROOT = os.path.dirname(os.path.abspath(__file__))
CACHE = "/tmp/wayback_cache.json"


def wayback_text(url: str, cache: dict) -> str:
    """نص الصفحة من أرشيف الإنترنت لو الموقع بيمنع القراءة."""
    if url in cache:
        return cache[url]
    text = ""
    try:
        r = requests.get("https://archive.org/wayback/available", params={"url": url}, timeout=15,
                         headers={"User-Agent": UA["User-Agent"]})
        snap = (r.json().get("archived_snapshots") or {}).get("closest") or {}
        if snap.get("available") and snap.get("url"):
            p = requests.get(snap["url"], timeout=20, headers=UA)
            if p.status_code == 200:
                text = html_to_text(p.text)
    except (requests.RequestException, ValueError):
        text = ""
    cache[url] = text
    return text


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--out", default="/tmp/verify2.json")
    args = ap.parse_args()
    db = os.path.join(ROOT, "data", "incidents.db")
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    gaz = {c["code"]: c for c in yaml.safe_load(
        open(os.path.join(ROOT, "config", "gazetteer.yml"), encoding="utf-8"))["countries"]}
    rows = [dict(r) for r in conn.execute(
        "SELECT id,date,published_at,country,country_code,location,party,munition,munition_inferred,"
        "killed,injured,title,description,url,verify_status FROM incidents ORDER BY id")]
    cache = json.load(open(CACHE)) if os.path.exists(CACHE) else {}
    results = []
    from concurrent.futures import ThreadPoolExecutor
    pool = ThreadPoolExecutor(max_workers=12)
    fetched = list(pool.map(lambda r: fetch_text(r["url"]), rows))
    blocked = [r for r, p in zip(rows, fetched) if p["status"] != 200 or len(p["text"]) < 300]
    wb_list = list(pool.map(lambda r: wayback_text(r["url"], cache), blocked))
    wb_map = {r["id"]: t for r, t in zip(blocked, wb_list)}
    print(f"اتقري {len(rows)} مصدر، منهم {len(blocked)} محجوب، رجع منهم {sum(1 for v in wb_list if v)} من الأرشيف")
    for rec, page in zip(rows, fetched):
        text, src = page["text"], "page"
        if page["status"] != 200 or len(text) < 300:
            wb = wb_map.get(rec["id"], "")
            if wb:
                text, src = wb, "wayback"
        issues, corr, status = [], {}, "verified"
        if not text or len(text) < 300:
            results.append({"id": rec["id"], "status": "needs_review", "src": "none",
                            "issues": [f"المصدر محجوب ({page['status']}) ومفيش نسخة أرشيف"], "corrections": {}})
            continue
        head = f"{rec['title'] or ''} {rec['description'] or ''} {text[:2000]}"
        if not _has_any(head, WEAPON_TERMS) or not _has_any(head, IMPACT_TERMS):
            results.append({"id": rec["id"], "status": "removed", "src": src,
                            "issues": ["مش واقعة سلاح متفجر (العنوان والوصف والنص مفيش سلاح/أثر)"],
                            "corrections": {}})
            continue
        # التاريخ: ميتا الصفحة أولًا، ولو تعارض نأخذ الأقدم
        page_date = _parse_page_date(page["published"])
        rec_date = (rec["date"] or "")[:10]
        try:
            y, mo, d = (int(x) for x in rec_date.split("-"))
        except ValueError:
            y, mo, d = 2026, 1, 1
        dates = _dates_in_text(text, y)
        if page_date and page_date != rec_date:
            if page_date[:4] == rec_date[:4]:
                corr["date"] = page_date
                issues.append(f"التاريخ اتصحّح من ميتا المصدر: {rec_date} -> {page_date}")
            else:
                results.append({"id": rec["id"], "status": "removed", "src": src,
                                "issues": [f"خبر من سنة {page_date[:4]} مش من سنة التقرير"],
                                "corrections": {}})
                continue
        elif dates and (y, mo, d) not in dates:
            cand = min(sorted(dates), key=lambda t: (abs(t[0] - y), t[1], t[2]))
            cand_s = f"{cand[0]}-{cand[1]:02d}-{cand[2]:02d}"
            older = min(cand_s, rec_date)
            if older[:4] != rec_date[:4]:
                results.append({"id": rec["id"], "status": "removed", "src": src,
                                "issues": [f"تاريخ المصدر {older} مش من سنة التقرير"], "corrections": {}})
                continue
            if older != rec_date:
                corr["date"] = older
                issues.append(f"التاريخ اتصحّح للأقدم: {rec_date} -> {older}")
        # الطرف/المكان/الذخيرة: أي حاجة مش في المصدر بتتشال، والواقعة تفضل
        if rec["party"] and rec["party"] not in ("غير محدد", "-") and not _mention_any(text, rec["party"]):
            corr["party"] = "غير محدد"
            issues.append(f"الطرف «{rec['party']}» مش في المصدر — اتشال الطرف")
        if rec["location"] and rec["location"] not in ("غير محدد", "-") and not _mention_any(text, rec["location"]):
            corr["location"] = "غير محدد"
            issues.append(f"المكان «{rec['location']}» مش في المصدر — اتشال المكان")
        if rec["munition"] and rec["munition"] not in ("غير محدد", "-") and not rec["munition_inferred"] \
                and not _mention_any(text, rec["munition"]):
            corr["munition"] = "غير محدد"
            issues.append(f"الذخيرة «{rec['munition']}» مش في المصدر — اتشالت")
        if rec["killed"] is not None and not _number_ok(rec["killed"], text):
            corr["killed"] = None
            issues.append(f"عدد القتلى {rec['killed']} مش في المصدر — اتشال")
        if rec["injured"] is not None and not _number_ok(rec["injured"], text):
            corr["injured"] = None
            issues.append(f"عدد المصابين {rec['injured']} مش في المصدر — اتشال")
        if corr:
            status = "corrected"
        results.append({"id": rec["id"], "status": status, "src": src, "issues": issues,
                        "corrections": corr})
    json.dump(results, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(cache, open(CACHE, "w", encoding="utf-8"))
    print("النتيجة:", dict(Counter(r["status"] for r in results)))
    print("مصدر الدليل:", dict(Counter(r["src"] for r in results)))
    if args.apply:
        for r in results:
            sets, vals = ["verify_status=?", "verify_note=?"], [r["status"], "; ".join(r["issues"])[:400]]
            for k, v in r["corrections"].items():
                sets.append(f"{k}=?")
                vals.append(v)
            vals.append(r["id"])
            conn.execute("UPDATE incidents SET " + ", ".join(sets) + " WHERE id=?", vals)
        conn.commit()
        print("اتطبّق.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
