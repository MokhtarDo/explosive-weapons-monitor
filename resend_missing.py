"""إعادة إرسال الملفات الناقصة لتقرير اليوم (للاستخدام اليدوي عند فشل جزئي)."""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from report import telegram_notify  # noqa: E402

ROOT = os.path.dirname(os.path.abspath(__file__))


def main() -> int:
    date = sys.argv[1] if len(sys.argv) > 1 else ""
    sent = json.load(open(os.path.join(ROOT, "state", "last_sent.json"), encoding="utf-8"))
    date = date or sent.get("date", "")
    targets = [
        (os.path.join(ROOT, "reports", f"cards-world-{date}-cumulative.docx"), f"تقرير تراكمي — العالم {date}"),
        (os.path.join(ROOT, "reports", f"cards-arab-{date}-cumulative.docx"), f"تقرير تراكمي — الدول العربية {date}"),
    ]
    results = []
    for path, caption in targets:
        if not os.path.exists(path):
            results.append({"file": os.path.basename(path), "ok": False, "error": "الملف مش موجود"})
            continue
        results.append(telegram_notify.send_document_detail(path, caption))
    print(json.dumps(results, ensure_ascii=False, indent=1))
    ok = sum(1 for r in results if r["ok"])
    print(f"اتبعث {ok} من {len(results)}")
    return 0 if ok == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
