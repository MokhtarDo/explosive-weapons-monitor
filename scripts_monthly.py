"""تقرير شهري منفصل (عالم + عربي) + ملخص مراجعة الشهر.

الاستخدام: python scripts_monthly.py 2026-12 [--from YYYY-MM-DD]

--from بيحدد بداية التغطية الفعلية للشهر (مثلًا 2026-12-19 = يوم ما بدأ الرصد)،
والصفوف الأقدم اللي دخلت بتعبئة رجعية بتفضل بره تقرير الشهر.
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



def _by_country(rows: list[dict]) -> list[dict]:
    """جدول الدول محسوب من صفوف النطاق نفسه (مش من السنة كلها)."""
    agg: dict[tuple, dict] = {}
    for r in rows:
        key = (r.get("country_code") or "", r.get("country") or "")
        item = agg.setdefault(key, {"country": r.get("country"), "country_code": r.get("country_code"),
                                    "incidents": 0, "killed": 0, "injured": 0})
        item["incidents"] += 1
        item["killed"] += r.get("killed") or 0
        item["injured"] += r.get("injured") or 0
    return sorted(agg.values(), key=lambda x: -x["incidents"])


def _counts(rows: list[dict]) -> dict:
    out: dict[str, int] = {}
    for r in rows:
        st = r.get("verify_status") or ""
        out[st] = out.get(st, 0) + 1
    return out


def main() -> int:
    if len(sys.argv) < 2:
        print("لازم تحدد الشهر بصيغة YYYY-MM")
        return 2
    month = sys.argv[1]
    from_date = ""
    if "--from" in sys.argv:
        from_date = sys.argv[sys.argv.index("--from") + 1]
    cfg = yaml.safe_load(open(os.path.join(ROOT, "config", "config.yml"), encoding="utf-8"))
    conn = store.connect(os.path.join(ROOT, "data", "incidents.db"))
    rows = store.month_rows(conn, month)
    if from_date:
        rows = [r for r in rows if (r.get("date") or "") >= from_date]
    by_country = _by_country(rows)
    counts = _counts(rows)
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
    for tag, sub, by_c, title, scope in (
        ("world", rows, [c for c in by_country],
         f"تقرير شهري — العالم — شهر {month}" + (f" (من {from_date})" if from_date else ""), ""),
        ("arab", arab_rows, [c for c in by_country if c.get("country_code") in ARAB_STATES],
         f"تقرير شهري — الدول العربية الـ٢٢ — شهر {month}" + (f" (من {from_date})" if from_date else ""),
         "للدول العربية"),
    ):
        path = os.path.join(ROOT, "reports", f"monthly-{tag}-{month}.docx")
        docx_report.build(month, sub, totals(sub), by_c, [], cfg, path, title_ar=title,
                          scope_ar=scope, restored=restored, verify_counts=counts,
                          period_word="الشهر", period_title=f"تقرير شهر {month}")
        out.append(path)
    print("اتعملت:", out)
    print("ملخص الشهر:", {"incidents": len(rows), "arab": len(arab_rows),
                          "restored": len(restored), **counts})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
