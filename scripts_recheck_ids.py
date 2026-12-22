"""إعادة فحص صفوف محددة: تحويل لينك جوجل لو لسه وسيط، ثم مطابقة البطاقة لنص المصدر.

الاستخدام:
    python scripts_recheck_ids.py 571 604 317 422      # فحص فقط
    python scripts_recheck_ids.py --apply 571 604      # يطبّق القرارات
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from extract.links import is_google_news, resolve_google_news  # noqa: E402
from extract.verify_incident import fetch_text, verify  # noqa: E402
import store.db  # noqa: E402

ROOT = os.path.dirname(os.path.abspath(__file__))


def load_gazetteer() -> dict:
    data = yaml.safe_load(open(os.path.join(ROOT, "config", "gazetteer.yml"), encoding="utf-8"))
    return {c["code"]: c for c in data.get("countries", [])}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("ids", nargs="+", type=int)
    ap.add_argument("--db", default=os.path.join(ROOT, "data", "incidents.db"))
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--out", default="/tmp/recheck.json")
    args = ap.parse_args()

    gaz = load_gazetteer()
    conn = store.db.connect(args.db)
    conn.row_factory = sqlite3.Row
    out = []
    for rid in args.ids:
        row = conn.execute("SELECT * FROM incidents WHERE id=?", (rid,)).fetchone()
        if not row:
            print(rid, "مش موجود")
            continue
        rec = dict(row)
        url = rec.get("url") or ""
        resolved = ""
        if is_google_news(url):
            resolved = resolve_google_news(url)
            print(f"#{rid} تحويل لينك جوجل:", (resolved or "فشل")[:90])
            if resolved:
                rec["url"] = resolved
        page = fetch_text(rec["url"])
        res = verify(rec, page["text"], page["status"], gaz, page["published"])
        item = {"id": rid, "url": rec["url"], "resolved_from_google": bool(resolved),
                "http": page["status"], "published": page["published"],
                "chars": len(page["text"]), "status": res["status"],
                "issues": res["issues"], "corrections": res["corrections"],
                "before": {k: rec.get(k) for k in ("date", "country", "location", "killed", "injured", "verify_status")},
                "head": page["text"][:300]}
        out.append(item)
        print(f"#{rid} {res['status']} | http={page['status']} pub={page['published']} chars={len(page['text'])}")
        for i in res["issues"]:
            print("   -", i)
        print("   نص:", item["head"][:220].replace("\n", " "))

    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)

    if args.apply:
        from extract.dedupe import url_hash
        for item in out:
            rid = item["id"]
            if item["resolved_from_google"]:
                h = url_hash(item["url"])
                other = conn.execute("SELECT id FROM incidents WHERE url_hash=? AND id<>?", (h, rid)).fetchone()
                if other:
                    conn.execute(
                        "UPDATE incidents SET url=?, url_hash=?, link_get=?, verify_status='removed', "
                        "verify_note=? WHERE id=?",
                        (item["url"], "%s#dup%d" % (h, rid), item["http"],
                         "مكرر: نفس لينك #%s بعد تحويل لينك جوجل" % other[0], rid))
                    print(f"#{rid} مكرر لـ#{other[0]} بعد التحويل — اتشال")
                    continue
                conn.execute("UPDATE incidents SET url=?, url_hash=?, link_get=? WHERE id=?",
                             (item["url"], h, item["http"], rid))
            else:
                conn.execute("UPDATE incidents SET link_get=? WHERE id=?", (item["http"], rid))
            conn.execute("UPDATE incidents SET verify_status=?, verify_note=? WHERE id=?",
                         (item["status"], "; ".join(item["issues"])[:400], rid))
            for key, val in item["corrections"].items():
                conn.execute(f"UPDATE incidents SET {key}=? WHERE id=?", (val, rid))
        conn.commit()
        print("اتطبّق على", len(out), "صف")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
