"""صفحة HTML بسيطة تتفتح على الموبايل وتنشر على GitHub Pages."""
from __future__ import annotations

import json
import os
from datetime import datetime

from jinja2 import Template

HERE = os.path.dirname(os.path.abspath(__file__))

AR_MONTHS = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
             "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]


def _load_template() -> Template:
    with open(os.path.join(HERE, "template.html.j2"), encoding="utf-8") as fh:
        return Template(fh.read())


def build(date: str, day_rows: list[dict], year_rows: list[dict], totals: dict,
          by_country: list[dict], days: list[dict], cfg: dict, out_path: str,
          files: dict | None = None, by_month: list[dict] | None = None,
          period_label: str = "", month_pages: list[dict] | None = None,
          pending_rows: list[dict] | None = None, restored_rows: list[dict] | None = None,
          notice: str = "", months_note: str = "") -> str:
    site = cfg.get("site", {})
    max_rows = site.get("max_rows_today", 300)
    max_year = site.get("max_rows_xlsx", 20000)
    html = _load_template().render(
        title=site.get("title_ar", "مرصد الأسلحة المتفجرة"),
        subtitle=site.get("subtitle_ar", ""),
        date=date,
        period_label=period_label,
        notice=notice,
        months_note=months_note,
        pending_rows=pending_rows or [],
        restored_rows=restored_rows or [],
        year=date[:4],
        rows=day_rows[:max_rows],
        year_rows=year_rows[:max_year],
        day_incidents=totals.get("day_incidents", 0),
        day_killed=totals.get("day_killed", 0),
        day_injured=totals.get("day_injured", 0),
        year_incidents=totals.get("year_incidents", 0),
        year_killed=totals.get("year_killed", 0),
        year_injured=totals.get("year_injured", 0),
        year_countries=totals.get("year_countries", 0),
        countries=by_country,
        months=[
            {**m, "label": AR_MONTHS[int(m["month"]) - 1] if m.get("month") else ""}
            for m in (by_month or [])
        ],
        days=days,
        month_pages=month_pages or [],
        files=files or {},
        generated_at=datetime.now().strftime("%Y-%m-%d %H:%M"),
    )
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(html)
    return out_path


def build_index(days: list[dict], totals: dict, cfg: dict, out_path: str, latest_date: str) -> str:
    """صفحة أرشيف بسيطة: كل الأيام + العدادات + لينك أحدث يوم."""
    site = cfg.get("site", {})
    links = "\n".join(
        f'<li><a href="{d["href"]}">{d["date"]}</a> — {d["incidents"]} واقعة</li>' for d in days
    )
    html = f"""<!DOCTYPE html>
<html lang="ar" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>أرشيف {site.get('title_ar','')}</title>
<style>body{{font-family:Tahoma,Arial,sans-serif;background:#f5f7fa;color:#16233a;margin:0}}
.wrap{{max-width:820px;margin:0 auto;padding:16px}}h1{{font-size:20px}}
ul{{line-height:2;background:#fff;border:1px solid #dfe6ef;border-radius:10px;padding:14px 30px}}
a{{color:#0b57a4}}</style></head><body><div class="wrap">
<h1>أرشيف التقارير اليومية</h1>
<p><a href="./index.html">أحدث يوم: {latest_date}</a></p>
<p>عداد سنة {latest_date[:4]}: {totals.get('year_incidents',0)} واقعة،
{totals.get('year_killed',0)} قتيل، {totals.get('year_injured',0)} مصاب،
{totals.get('year_countries',0)} دولة.</p>
<ul>{links}</ul>
</div></body></html>"""
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(html)
    return out_path


def write_year_json(year_rows: list[dict], out_path: str) -> str:
    """نسخة JSON من بيانات السنة للاستخدام في أي تحليل خارجي."""
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(year_rows, fh, ensure_ascii=False, indent=1, default=str)
    return out_path
