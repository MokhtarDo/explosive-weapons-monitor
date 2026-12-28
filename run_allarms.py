#!/usr/bin/env python3
"""التشغيل اليومي للرصد الشامل للأسلحة: 3 تقارير في ملف واحد لكل واحد.

    python run_allarms.py                    # التلاتة بتاريخ النهاردة (بتوقيت القاهرة)
    python run_allarms.py --no-notify        # بناء بدون إرسال (اختبار)
    python run_allarms.py --date 2026-12-24  # تاريخ تقرير محدد
    python run_allarms.py --limit 80         # حد أخبار للاختبار السريع

الإرسال على بوت مرصد الأسلحة (TELEGRAM_BOT_TOKEN) — مش بوت Moktar بتاع تقرير الدول العربية.
"""
from __future__ import annotations

import argparse
import logging
import sys

from allarms import pipeline


def main() -> int:
    ap = argparse.ArgumentParser(description="تقارير الرصد اليومي: حوادث + صفقات + تجارة غير مشروعة")
    ap.add_argument("--date", default="", help="تاريخ التقرير YYYY-MM-DD (افتراضي: النهاردة بتوقيت القاهرة)")
    ap.add_argument("--no-notify", action="store_true", help="بناء التقارير بدون إرسال تليجرام")
    ap.add_argument("--limit", type=int, default=0, help="حد أقصى لعدد الأخبار (للاختبار)")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%H:%M:%S",
    )

    result = pipeline.run(args.date or None, notify=not args.no_notify, limit=args.limit)
    print(f"التاريخ: {result['date']}")
    for key, label in (("incidents", "حوادث"), ("deals", "صفقات"), ("illicit", "تجارة غير مشروعة")):
        part = result[key]
        print(f"[{label}] صفوف: {part['rows']} — ملف: {part['docx']}")
    print(f"جديد في السجل: {result['saved']}")
    if result["sent"]:
        ok = sum(1 for s in result["sent"] if s["ok"])
        print(f"اتبعث: {ok} من {len(result['sent'])} ملف")
        for item in result["sent"]:
            if not item["ok"]:
                print(f"  فشل: {item['file']} — {item['error']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
