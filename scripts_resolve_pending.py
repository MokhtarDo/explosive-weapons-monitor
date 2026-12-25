"""يحاول تحويل لينكات جوجل الوسيطة اللي فضلت في القاعدة، وبعدها يتحقق من تاريخ المصدر.

الصفوف اللي لينكها اتحوّل: بيتحدّث اللينك والهاش، ويتشغّل عليها نفس الفاحص (تاريخ المصدر،
الحقول، الأرقام). الصفوف اللي بتطلع خارج سنة التقرير بتتشال، واللي بتطلع مكررة بتتدمج.
اللي لسه ما اتحوّلش بيفضل needs_review بنوتة واضحة.
"""
from __future__ import annotations

import argparse
import os
import sys

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import store.db  # noqa: E402
from extract.dedupe import url_hash  # noqa: E402
from extract.links import resolve_google_news  # noqa: E402
from extract.verify_incident import fetch_text, verify  # noqa: E402

ROOT = os.path.dirname(os.path.abspath(__file__))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=os.path.join(ROOT, "data", "incidents.db"))
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    gaz = {c["code"]: c for c in
           (yaml.safe_load(open(os.path.join(ROOT, "config", "gazetteer.yml"), encoding="utf-8"))
            .get("countries") or [])}
    conn = store.db.connect(args.db)
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM incidents WHERE url LIKE '%news.google.com%' ORDER BY id")]
    if args.limit:
        rows = rows[:args.limit]
    print("صفوف لينكها جوجل:", len(rows))
    resolved = failed = 0
    for rec in rows:
        rid = rec["id"]
        target = resolve_google_news(rec["url"])
        if not target:
            failed += 1
            conn.execute(
                "UPDATE incidents SET verify_status='needs_review', verify_note=? WHERE id=?",
                ("لينك جوجل الوسيط ما اتحوّلش — مش صف معتمد (محاولة تانية فشلت)", rid))
            print(f"#{rid} فشل التحويل")
            continue
        resolved += 1
        h = url_hash(target)
        other = conn.execute("SELECT id FROM incidents WHERE url_hash=? AND id<>?", (h, rid)).fetchone()
        if other:
            conn.execute(
                "UPDATE incidents SET url=?, url_hash=?, verify_status='removed', verify_note=? WHERE id=?",
                (target, "%s#dup%d" % (h, rid), "مكرر: نفس لينك #%s بعد تحويل لينك جوجل" % other["id"], rid))
            print(f"#{rid} → {target[:70]} (مكرر لـ#{other['id']})")
            continue
        conn.execute("UPDATE incidents SET url=?, url_hash=? WHERE id=?", (target, h, rid))
        rec["url"] = target
        page = fetch_text(target)
        res = verify(rec, page["text"], page["status"], gaz, page["published"])
        conn.execute("UPDATE incidents SET link_get=?, verify_status=?, verify_note=? WHERE id=?",
                     (page["status"], res["status"], "; ".join(res["issues"])[:400], rid))
        for key, val in res["corrections"].items():
            conn.execute(f"UPDATE incidents SET {key}=? WHERE id=?", (val, rid))
        print(f"#{rid} → {target[:70]} | {res['status']} | {'; '.join(res['issues'])[:80]}")
    if args.apply:
        conn.commit()
        print("اتحفظ:", resolved, "تحويل ناجح /", failed, "فشل")
    else:
        conn.rollback()
        print("تجربة بدون حفظ:", resolved, "كان ممكن يتحوّل /", failed, "فشل")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
