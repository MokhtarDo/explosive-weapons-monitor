"""معالجة أوامر تليجرام: /arab و /today و /stats و /help.

القاعدة الأمنية: البوت بيرد بس على شات محمد المحفوظ، وأي شات تاني بيتجاهله تمامًا.
"""
from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime

from report import docx_cards, telegram_notify, xlsx_report
from store import db as store

log = logging.getLogger(__name__)

# الدول العربية الـ٢٢ (كود ISO)
ARAB_STATES = ["EG", "DZ", "TN", "LY", "MA", "MR", "SD", "SO", "DJ", "KM",
               "JO", "LB", "SY", "IQ", "SA", "YE", "KW", "QA", "BH", "AE", "OM", "PS"]

HELP_TEXT = (
    "<b>أوامر مرصد الأسلحة المتفجرة</b>\n"
    "/today — وقائع النهاردة بأسطر قصيرة\n"
    "/arab — ملف Word بالدول العربية الـ٢٢ (تراكمي) + Excel\n"
    "/month 2027-01 — ملف Word بكل وقائع الشهر ده ببطاقات كاملة\n"
    "/monthly — قائمة الشهور المتاحة وأعدادها\n"
    "/stats — العدادات التراكمية وأعلى ١٠ دول\n"
    "/help — قائمة الأوامر دي"
)

MONTH_RE = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")
AR_MONTH_NAMES = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
                  "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]


def month_label(month: str) -> str:
    """2026-12 → ديسمبر 2026"""
    try:
        y, m = month.split("-")
        return f"{AR_MONTH_NAMES[int(m) - 1]} {y}"
    except (ValueError, IndexError):
        return month


def parse_command(text: str) -> str:
    """بيحوّل نص الرسالة لأمر واحد من مجموعة معروفة، أو 'unknown'."""
    return parse_command_full(text)[0]


def parse_command_full(text: str) -> tuple[str, str]:
    """(الأمر, الوسيط): /month 2027-01 → ("month", "2027-01")."""
    text = (text or "").strip()
    m = re.match(r"^/([a-zA-Z_]+)(?:@\w+)?\s*(.*)$", text)
    if not m:
        return "unknown", ""
    cmd, arg = m.group(1).lower(), (m.group(2) or "").strip()
    if cmd in {"today", "arab", "stats", "help", "start", "monthly"}:
        return cmd, arg
    if cmd == "month":
        return "month", arg
    return "unknown", ""


def _today(conn, cfg, date: str) -> list[str]:
    rows = store.day_rows(conn, date)
    year_tot = store.totals(conn, date[:4])
    by_country = store.by_country(conn, date[:4])
    totals = {
        "day_incidents": len(rows),
        "day_killed": sum(r.get("killed") or 0 for r in rows),
        "day_injured": sum(r.get("injured") or 0 for r in rows),
        "year_incidents": year_tot.get("incidents", 0),
        "year_killed": year_tot.get("killed", 0),
        "year_countries": year_tot.get("countries", 0),
    }
    base = os.environ.get("PAGES_URL", "").rstrip("/")
    return telegram_notify.build_messages(
        date, rows, totals, {"page": f"{base}/" if base else ""}, by_country,
        mode=cfg.get("telegram", {}).get("mode", "compact"),
        page_url=f"{base}/" if base else "",
        max_messages=int(cfg.get("telegram", {}).get("max_messages", 6) or 0),
    )


def _stats(conn, date: str) -> list[str]:
    year = date[:4]
    tot = store.totals(conn, year)
    by_country = store.by_country(conn, year)
    by_month = store.by_month(conn, year)
    top = " | ".join(f"{c['country']} {c['incidents']}" for c in by_country[:10] if c.get("incidents"))
    months = " | ".join(f"{m['month']}: {m['incidents']}" for m in by_month)
    lines = [
        f"<b>عدادات سنة {year} لحد {date}</b>",
        f"الوقائع: <b>{tot.get('incidents', 0)}</b> | القتلى: <b>{tot.get('killed', 0)}</b> | "
        f"المصابين: <b>{tot.get('injured', 0)}</b> | الدول: <b>{tot.get('countries', 0)}</b>",
        f"وقائع بلينك مصدر: {tot.get('with_source', 0)} من {tot.get('incidents', 0)}",
        "",
        f"<b>أعلى ١٠ دول:</b>\n{top}",
        "",
        f"<b>شهر بشهر:</b>\n{months}",
        "",
        f"<b>الشهور المتاحة:</b> " + " | ".join(f"{m['month']} ({m['incidents']})" for m in store.available_months(conn)),
    ]
    return ["\n".join(lines)]


def _arab(conn, cfg, date: str, out_dir: str) -> tuple[list[str], list[str]]:
    """بيبني ملف Word وExcel بالدول العربية ويرجع (رسائل, مسارات الملفات)."""
    year = date[:4]
    rows = [r for r in store.year_rows(conn, year) if r.get("country_code") in ARAB_STATES]
    by_country = [c for c in store.by_country(conn, year) if c.get("country_code") in ARAB_STATES]
    totals = {
        "day_incidents": len(rows),
        "day_killed": sum(r.get("killed") or 0 for r in rows),
        "day_injured": sum(r.get("injured") or 0 for r in rows),
        "day_countries": len({r.get("country_code") for r in rows if r.get("country_code")}),
        "year_incidents": len(rows),
        "year_killed": sum(r.get("killed") or 0 for r in rows),
        "year_injured": sum(r.get("injured") or 0 for r in rows),
        "year_countries": len({r.get("country_code") for r in rows if r.get("country_code")}),
    }
    os.makedirs(out_dir, exist_ok=True)
    docx_path = os.path.join(out_dir, f"arab-states-cards-{date}.docx")
    xlsx_path = os.path.join(out_dir, f"arab-states-{date}.xlsx")
    docx_cards.build(date, rows, totals, by_country, cfg, docx_path,
                     "وقائع الأسلحة المتفجرة — الدول العربية الـ٢٢ (تراكمي)")
    xlsx_report.build(date, rows, rows, totals, by_country, xlsx_path)

    top = " | ".join(f"{c['country']} {c['incidents']}" for c in by_country[:10])
    msg = (
        f"<b>الدول العربية — من 1 يناير {year} لحد {date}</b>\n"
        f"الوقائع: <b>{len(rows)}</b> | القتلى: <b>{totals['year_killed']}</b> | "
        f"المصابين: <b>{totals['year_injured']}</b> | الدول: <b>{totals['year_countries']}</b>\n"
        f"{top}\n"
        f"الملفات جاية في الرسالة اللي بعد دي."
    )
    return [msg], [docx_path, xlsx_path]


def _month(conn, cfg, arg: str, out_dir: str, date: str) -> tuple[list[str], list[str]]:
    """ملف بطاقات كامل لشهر معيّن + رسالة ملخص."""
    if not arg:
        return [f"استخدم: <code>/month 2027-01</code>\n\n" + _monthly(conn)], []
    if not MONTH_RE.match(arg):
        return [f"الصيغة غلط: <code>{arg}</code>. اكتب الشهر بالشكل <code>/month 2027-01</code>."], []
    rows = store.month_rows(conn, arg)
    if not rows:
        return [f"مفيش وقائع مسجّلة في {month_label(arg)} لحد دلوقتي.\n\n" + _monthly(conn)], []
    killed = sum(r.get("killed") or 0 for r in rows)
    injured = sum(r.get("injured") or 0 for r in rows)
    by_country: dict[str, int] = {}
    for r in rows:
        key = r.get("country") or "غير محدد"
        by_country[key] = by_country.get(key, 0) + 1
    top = sorted(by_country.items(), key=lambda kv: kv[1], reverse=True)[:10]
    totals = {
        "day_incidents": len(rows),
        "day_killed": killed,
        "day_injured": injured,
        "day_countries": len(by_country),
        "year_incidents": len(rows),
        "year_killed": killed,
        "year_injured": injured,
        "year_countries": len(by_country),
    }
    by_country_list = [{"country": k, "incidents": v} for k, v in top]
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"month-{arg}.docx")
    docx_cards.build(arg, rows, totals, by_country_list, cfg, path,
                     f"وقائع الأسلحة المتفجرة — {month_label(arg)}")
    msg = (
        f"<b>{month_label(arg)}</b>\n"
        f"الوقائع: <b>{len(rows)}</b> | القتلى: <b>{killed}</b> | المصابين: <b>{injured}</b> | "
        f"الدول: <b>{len(by_country)}</b>\n"
        + " | ".join(f"{k} {v}" for k, v in top)
        + "\nالملف الكامل جاي في الرسالة اللي بعد دي."
    )
    return [msg], [path]


def _monthly(conn) -> str:
    months = store.available_months(conn)
    if not months:
        return "مفيش أي وقائع مسجّلة لحد دلوقتي."
    lines = [f"• {month_label(m['month'])} — {m['incidents']} واقعة ({m['killed']} قتيل)" for m in months]
    return "<b>الشهور المتاحة:</b>\n" + "\n".join(lines) + "\n\nللتفاصيل: <code>/month 2026-12</code>"


def handle(conn, cfg: dict, chat_id: str, text: str, date: str, out_dir: str):
    """بيرجع (قائمة رسائل نصية, قائمة ملفات) للأمر ده."""
    cmd, arg = parse_command_full(text)
    log.info("أمر من %s: %s %s", chat_id, cmd, arg)
    if cmd in ("help", "start"):
        return [HELP_TEXT], []
    if cmd == "today":
        return _today(conn, cfg, date), []
    if cmd == "stats":
        return _stats(conn, date), []
    if cmd == "arab":
        return _arab(conn, cfg, date, out_dir)
    if cmd == "month":
        return _month(conn, cfg, arg, out_dir, date)
    if cmd == "monthly":
        return [_monthly(conn)], []
    return ([
        "مش فاهم الأمر ده.\n" + HELP_TEXT
    ], [])


# ---------- حالة الأوفست ----------
def load_state(path: str) -> dict:
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as fh:
                return json.load(fh) or {}
        except ValueError:
            log.warning("ملف الحالة تالف — هبدأ من جديد")
    return {}


def save_state(path: str, state: dict) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(state, fh, ensure_ascii=False, indent=1)
