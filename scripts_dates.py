"""تصحيح تاريخ الواقعة من نص الخبر (مش من تاريخ الصفحة) + كشف إعادة النشر."""
from __future__ import annotations

import argparse, json, os, re, sqlite3, sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from extract.verify_incident import _dates_in_text, fetch_text  # noqa: E402

ROOT = os.path.dirname(os.path.abspath(__file__))
URL_DATE = re.compile(r"/(20\d\d)[/-](\d{1,2})(?:[/-](\d{1,2}))?/")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    conn = sqlite3.connect(os.path.join(ROOT, "data", "incidents.db"))
    conn.row_factory = sqlite3.Row
    rows = [dict(r) for r in conn.execute(
        "select id,date,published_at,url,country,title,killed from incidents "
        "where verify_status in ('verified','corrected')")]
    with ThreadPoolExecutor(max_workers=12) as pool:
        pages = list(pool.map(lambda r: fetch_text(r["url"]), rows))
    changes, stats = [], Counter()
    for rec, page in zip(rows, pages):
        rec_date = rec["date"][:10]
        y = int(rec_date[:4])
        cands = []
        # 1) تاريخ كامل مذكور في نص الخبر
        for (yy, mm, dd) in _dates_in_text(page["text"], y):
            if 2000 < yy <= 2026:
                cands.append(f"{yy}-{mm:02d}-{dd:02d}")
        # 2) تاريخ قديم في الـURL
        m = URL_DATE.search(rec["url"])
        url_date = ""
        if m:
            yy, mm = int(m.group(1)), int(m.group(2))
            if 1 <= mm <= 12 and yy != y:
                url_date = f"{yy}-{mm:02d}-01"
        if url_date:
            changes.append((rec, url_date, "تاريخ قديم في لينك المقال"))
            stats["url"] += 1
            continue
        old = sorted([c for c in cands if c < rec_date])[:1]
        if old:
            changes.append((rec, old[0], f"تاريخ الواقعة مذكور في نص الخبر ({old[0]})"))
            stats["text"] += 1
    for rec, newd, why in changes:
        print(f"  id={rec['id']} {rec['country']} | {rec['date'][:10]} -> {newd} | {why[:70]}")
        if args.apply:
            conn.execute("update incidents set date=?, verify_note=coalesce(verify_note,'')||' | '||? where id=?",
                         (newd, why, rec["id"]))
    if args.apply:
        conn.commit()
    print("تغييرات:", len(changes), dict(stats))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
