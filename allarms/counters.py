"""العدادات: أرقام اليوم والتراكمي + لوحة عدادات HTML.

كل رقم بيتحسب من السجل. المعلّق للمراجعة مش بيدخل في العدّاد الأساسي،
وبيظهر في سطر منفصل عشان مايتخلطش بالمقبول.
"""

from __future__ import annotations

import html
from datetime import datetime
from pathlib import Path

from .config_legacy import CATEGORIES, REPORTS_DIR, UNKNOWN, VERIFIED
from .incidents import IncidentStore, to_int, today_iso


def _sum(rows: list[dict], column: str) -> int:
    return sum(to_int(row.get(column)) or 0 for row in rows)


def counters_for(rows: list[dict]) -> dict:
    """أرقام مجموعة صفوف: المقبول بس في العدّاد الأساسي."""
    accepted = [row for row in rows if row.get("verification") == VERIFIED]
    by_category = {}
    for category in CATEGORIES:
        group = [row for row in accepted if row.get("category") == category]
        by_category[category] = {
            "incidents": len(group),
            "killed": _sum(group, "killed"),
            "injured": _sum(group, "injured"),
        }
    countries = {
        row.get("country") for row in accepted
        if row.get("country") not in ("", None, UNKNOWN)
    }
    return {
        "incidents": len(accepted),
        "killed": _sum(accepted, "killed"),
        "injured": _sum(accepted, "injured"),
        "civilian_killed": _sum(accepted, "civilian_killed"),
        "civilian_injured": _sum(accepted, "civilian_injured"),
        "countries": len(countries),
        "country_names": sorted(countries),
        "by_category": by_category,
        "rows": len(rows),
        "pending": len(rows) - len(accepted),
    }


def day_counters(store: IncidentStore, day: str | None = None) -> dict:
    day = day or today_iso()
    data = counters_for(store.rows_on(day))
    data["day"] = day
    return data


def total_counters(store: IncidentStore) -> dict:
    rows = store.rows()
    data = counters_for(rows)
    days = sorted({row.get("date_collected") for row in rows if row.get("date_collected")})
    data["since"] = days[0] if days else None
    data["days"] = len(days)
    return data


def format_counters(day_data: dict, total_data: dict) -> list[str]:
    """سطرين أو تلاتة بيتحطوا في أول الحصر."""
    lines = [
        f"العداد النهاردة: {day_data['incidents']} حادثة | "
        f"قتلى {day_data['killed']} | مصابين {day_data['injured']} | "
        f"دول {day_data['countries']}",
        f"العداد التراكمي من {total_data['since'] or 'بداية التشغيل'}: "
        f"{total_data['incidents']} حادثة | قتلى {total_data['killed']} | "
        f"مصابين {total_data['injured']} | دول {total_data['countries']}",
    ]
    today_categories = [
        f"{name} {item['incidents']}"
        for name, item in day_data["by_category"].items()
        if item["incidents"]
    ]
    if today_categories:
        lines.append("النهاردة لكل فئة: " + " — ".join(today_categories))
    if day_data["pending"]:
        lines.append(f"⚠️ معلّق للمراجعة: {day_data['pending']} حادثة (مش محسوبة فوق)")
    return lines


# ---------- لوحة العدادات ----------
def _last_days(store: IncidentStore, limit: int = 14) -> list[dict]:
    rows = store.rows()
    days = sorted({row.get("date_collected") for row in rows if row.get("date_collected")})
    out = []
    for day in days[-limit:][::-1]:
        data = counters_for([row for row in rows if row.get("date_collected") == day])
        out.append({"day": day, **data})
    return out


def _country_table(store: IncidentStore, limit: int = 15) -> list[dict]:
    accepted = [row for row in store.rows() if row.get("verification") == VERIFIED]
    buckets: dict[str, dict] = {}
    for row in accepted:
        name = row.get("country") or UNKNOWN
        bucket = buckets.setdefault(name, {"country": name, "incidents": 0, "killed": 0, "injured": 0})
        bucket["incidents"] += 1
        bucket["killed"] += to_int(row.get("killed")) or 0
        bucket["injured"] += to_int(row.get("injured")) or 0
    return sorted(buckets.values(), key=lambda b: (-b["incidents"], -b["killed"]))[:limit]


def build_dashboard(store: IncidentStore, path: Path | str | None = None) -> dict:
    """صفحة HTML واحدة بالعدادات، تنفع تتحط على GitHub Pages."""
    target = Path(path or (Path(__file__).resolve().parent / "dashboard.html"))
    day = day_counters(store)
    total = total_counters(store)
    days = _last_days(store)
    countries = _country_table(store)
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")

    def esc(value) -> str:
        return html.escape(str(value))

    def card(title: str, value, note: str = "") -> str:
        return (
            f'<div class="card"><div class="label">{esc(title)}</div>'
            f'<div class="value">{esc(value)}</div>'
            f'<div class="note">{esc(note)}</div></div>'
        )

    category_rows = "".join(
        f"<tr><td>{esc(name)}</td><td>{item['incidents']}</td>"
        f"<td>{item['killed']}</td><td>{item['injured']}</td>"
        f"<td>{day['by_category'][name]['incidents']}</td></tr>"
        for name, item in total["by_category"].items()
    )
    country_rows = "".join(
        f"<tr><td>{esc(item['country'])}</td><td>{item['incidents']}</td>"
        f"<td>{item['killed']}</td><td>{item['injured']}</td></tr>"
        for item in countries
    ) or '<tr><td colspan="4">مفيش بيانات لسه</td></tr>'
    day_rows = "".join(
        f"<tr><td>{esc(item['day'])}</td><td>{item['incidents']}</td>"
        f"<td>{item['killed']}</td><td>{item['injured']}</td><td>{item['countries']}</td></tr>"
        for item in days
    ) or '<tr><td colspan="5">مفيش بيانات لسه</td></tr>'

    page = f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>وقائع الأسلحة — لوحة العدادات</title>
<style>
  :root {{ --bg:#0f1720; --card:#182430; --ink:#eef4f8; --muted:#8fa6b8; --accent:#4cc2ff; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; padding:24px; background:var(--bg); color:var(--ink);
         font-family:"Noto Sans Arabic","Segoe UI",Tahoma,sans-serif; }}
  h1 {{ font-size:22px; margin:0 0 4px; }}
  .sub {{ color:var(--muted); font-size:13px; margin-bottom:20px; }}
  .cards {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:12px; }}
  .card {{ background:var(--card); border-radius:14px; padding:16px; }}
  .label {{ color:var(--muted); font-size:12px; }}
  .value {{ font-size:30px; font-weight:700; margin-top:6px; }}
  .note {{ color:var(--muted); font-size:11px; margin-top:4px; }}
  h2 {{ font-size:16px; margin:28px 0 10px; }}
  table {{ width:100%; border-collapse:collapse; background:var(--card); border-radius:12px; overflow:hidden; }}
  th, td {{ padding:9px 12px; text-align:right; font-size:13px; border-bottom:1px solid #223243; }}
  th {{ background:#1e2c3a; color:var(--accent); font-weight:600; }}
  tr:last-child td {{ border-bottom:none; }}
  footer {{ color:var(--muted); font-size:11px; margin-top:24px; line-height:1.7; }}
</style>
</head>
<body>
  <h1>وقائع الأسلحة — لوحة العدادات</h1>
  <div class="sub">آخر تحديث: {esc(stamp)} — الأرقام بتتحسب من السجل ({esc(total['rows'])} صف)</div>

  <div class="cards">
    {card("حوادث النهاردة", day['incidents'], day['day'])}
    {card("قتلى النهاردة", day['killed'])}
    {card("مصابين النهاردة", day['injured'])}
    {card("دول النهاردة", day['countries'])}
  </div>

  <h2>العدّاد التراكمي</h2>
  <div class="cards">
    {card("إجمالي الحوادث", total['incidents'], f"من {total['since'] or 'بداية التشغيل'}")}
    {card("إجمالي القتلى", total['killed'])}
    {card("إجمالي المصابين", total['injured'])}
    {card("عدد الدول", total['countries'])}
    {card("أيام فيها تسجيل", total['days'])}
    {card("معلّق للمراجعة", total['pending'], "مش محسوب في الأرقام")}
  </div>

  <h2>لكل فئة</h2>
  <table>
    <tr><th>الفئة</th><th>حوادث (تراكمي)</th><th>قتلى</th><th>مصابين</th><th>حوادث النهاردة</th></tr>
    {category_rows}
  </table>

  <h2>أعلى الدول</h2>
  <table>
    <tr><th>الدولة</th><th>حوادث</th><th>قتلى</th><th>مصابين</th></tr>
    {country_rows}
  </table>

  <h2>آخر الأيام</h2>
  <table>
    <tr><th>اليوم</th><th>حوادث</th><th>قتلى</th><th>مصابين</th><th>دول</th></tr>
    {day_rows}
  </table>

  <footer>
    الأرقام من السجل الآلي، والمعلّق للمراجعة مش داخل في العدّاد الأساسي.<br>
    «غير مسجل» معناها إن المعلومة مش مذكورة في المصدر — مفيش أي رقم مخمّن.<br>
    الملف بيتولد تلقائيًا من <code>data/incidents.csv</code>.
  </footer>
</body>
</html>
"""
    target.write_text(page, encoding="utf-8")
    return {"status": "ok", "file": str(target), "rows": total["rows"]}
