"""تقرير شهري منفصل (عالم + عربي) + ملخص مراجعة الشهر.

الاستخدام: python scripts_monthly.py 2026-12
"""
from __future__ import annotations

import os
import sqlite3
import sys

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bot.commands import ARAB_STATES  # noqa: E402
from report import docx_report  # noqa: E402
from store import db as store  # noqa: E402

ROOT = os.path.dirname(os.path.abspath(__file__))


def main() -> int:
    if len(sys.argv) < 2:
        print("لازم تحدد الشهر بصيغة YYYY-MM")
        return 2
    month = sys.argv[1]
    cfg = yaml.safe_load(open(os.path.join(ROOT, "config", "config.yml"), encoding="utf-8"))
    conn = store.connect(os.path.join(ROOT, "data", "incidents.db"))
    rows = store.month_rows(conn, month)
    by_country = [c for c in store.by_country(conn, month[:4]) if c.get("country_code")]
    counts = store.verify_counts(conn, month)
    restored = [r for r in rows if (r.get("first_seen") or "")[:10] > (r.get("date") or "")]

    def totals(sub: list[dict]) -> dict:
        return {
            "day_incidents": len(sub),
            "day_killed": sum(r.get("killed") or 0 for r in sub),
            "day_injured": sum(r.get("injured") or 0 for r in sub),
            "day_countries": len({r.get("country_code") for r in sub if r.get("country_code")}),
            "year_incidents": len(sub),
            "year_killed": sum(r.get("killed") or 0 for r in sub),
            "year_injured": sum(r.get("injured") or 0 for r in sub),
            "year_countries": len({r.get("country_code") for r in sub if r.get("country_code")}),
        }

    arab_rows = [r for r in rows if r.get("country_code") in ARAB_STATES]
    out = []
    for tag, sub, by_c, title in (
        ("world", rows, [c for c in by_country], f"تقرير شهري — العالم — شهر {month}"),
        ("arab", arab_rows, [c for c in by_country if c.get("country_code") in ARAB_STATES],
         f"تقرير شهري — الدول العربية الـ٢٢ — شهر {month}"),
    ):
        path = os.path.join(ROOT, "reports", f"monthly-{tag}-{month}.docx")
        docx_report.build(month, sub, totals(sub), by_c, [], cfg, path, title_ar=title,
                          scope_ar="للشهر", restored=restored, verify_counts=counts)
        out.append(path)
    print("اتعملت:", out)
    print("ملخص الشهر:", {"incidents": len(rows), "arab": len(arab_rows),
                          "restored": len(restored), **counts})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
