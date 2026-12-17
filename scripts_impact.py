"""تعبئة عمود «الأثر» بنص المصدر الحرفي لكل الوقائع (مش المتشالة)."""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from extract.impact_quote import impact_quote  # noqa: E402
from extract.verify_incident import fetch_text  # noqa: E402

ROOT = os.path.dirname(os.path.abspath(__file__))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=os.path.join(ROOT, "data", "incidents.db"))
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    conn = sqlite3.connect(args.db)
    conn.row_factory = sqlite3.Row
    rows = [dict(r) for r in conn.execute(
        "SELECT id,url,title,description,impact FROM incidents WHERE COALESCE(verify_status,'') <> 'removed'")]
    print("وقائع:", len(rows))
    got = 0
    stats = Counter()
    for rec in rows:
        page = fetch_text(rec["url"])
        quote = impact_quote(page["text"]) if page["status"] == 200 else ""
        src = "page"
        if not quote:
            quote = impact_quote(f"{rec['title']} {rec['description'] or ''}")
            src = "feed"
        if quote:
            got += 1
            stats[src] += 1
        new_val = quote if quote else "المصدر مذكرش"
        if args.apply and new_val != (rec["impact"] or ""):
            conn.execute("UPDATE incidents SET impact=? WHERE id=?", (new_val, rec["id"]))
        if got <= 5 and quote:
            print(f"  id={rec['id']} [{src}] {quote[:110]}")
    if args.apply:
        conn.commit()
    print(f"فيه أثر مذكور في المصدر: {got} — مفيش: {len(rows) - got}")
    print("مصدر الأثر:", dict(stats))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
