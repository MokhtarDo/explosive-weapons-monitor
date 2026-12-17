"""مراجعة كل الوقائع في القاعدة: مطابقة البطاقة لنص المصدر.

الاستخدام:
    python scripts_verify_db.py            # فحص فقط + تقرير
    python scripts_verify_db.py --apply    # يطبّق التصحيحات ويعلّم المحتاج مراجعة
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from collections import Counter

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from extract.verify_incident import verify_many  # noqa: E402

ROOT = os.path.dirname(os.path.abspath(__file__))


def load_gazetteer() -> dict:
    data = yaml.safe_load(open(os.path.join(ROOT, "config", "gazetteer.yml"), encoding="utf-8"))
    return {c["code"]: c for c in data.get("countries", [])}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=os.path.join(ROOT, "data", "incidents.db"))
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--out", default="/tmp/verify.json")
    args = ap.parse_args()

    conn = sqlite3.connect(args.db)
    conn.row_factory = sqlite3.Row
    rows = [dict(r) for r in conn.execute(
        "SELECT id,date,published_at,country,country_code,location,party,munition,"
        "munition_inferred,killed,injured,title,url,source_name FROM incidents ORDER BY date")]
    print(f"وقائع للفحص: {len(rows)}")
    results = verify_many(rows, load_gazetteer())
    json.dump(results, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    counts = Counter(r["status"] for r in results)
    print("النتيجة:", dict(counts))
    reasons = Counter()
    for r in results:
        for iss in r["issues"]:
            key = iss.split("«")[0].split("(")[0].strip()
            reasons[key] += 1
    print("أسباب:", dict(reasons.most_common(12)))
    for r in results:
        if r["status"] != "verified":
            print(f"  [{r['status']}] id={r['id']} http={r['http']} :: {'; '.join(r['issues'])[:150]}")

    if args.apply:
        cur = conn.cursor()
        cur.execute("PRAGMA table_info(incidents)")
        cols = {c[1] for c in cur.fetchall()}
        for col in ("verify_status", "verify_note"):
            if col not in cols:
                cur.execute(f"ALTER TABLE incidents ADD COLUMN {col} TEXT")
        for r in results:
            corr = r["corrections"]
            sets, vals = ["verify_status=?", "verify_note=?"], [r["status"], "; ".join(r["issues"])[:400]]
            for k, v in corr.items():
                sets.append(f"{k}=?")
                vals.append(v)
            vals.append(r["id"])
            cur.execute(f"UPDATE incidents SET {', '.join(sets)} WHERE id=?", vals)
        conn.commit()
        print("اتطبّق على القاعدة.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
