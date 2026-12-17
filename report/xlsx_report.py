"""ملف Excel: ورقة وقائع اليوم + ورقة كل السنة + ورقة ملخص."""
from __future__ import annotations

import os

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

HEADERS = ["التاريخ", "الدولة", "المكان", "الطرف المنسوب", "نوع الذخيرة", "طريقة الإطلاق",
           "القتلى", "المصابين", "اللي اتضرر", "الوصف", "المصدر", "اللينك"]
KEYS = ["date", "country", "location", "party", "munition", "delivery", "killed", "injured",
        "impact", "description", "source_name", "url"]
WIDTHS = [12, 16, 18, 26, 26, 18, 8, 9, 22, 60, 22, 45]

_THIN = Side(style="thin", color="BBBBBB")
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)
_HEAD_FILL = PatternFill("solid", fgColor="1F3864")
_HEAD_FONT = Font(name="Arial", bold=True, color="FFFFFF", size=11)
_BODY_FONT = Font(name="Arial", size=10)


def _sheet(ws, rows: list[dict]) -> None:
    ws.sheet_view.rightToLeft = True
    ws.append(HEADERS)
    for i, width in enumerate(WIDTHS, start=1):
        ws.column_dimensions[get_column_letter(i)].width = width
    for cell in ws[1]:
        cell.font = _HEAD_FONT
        cell.fill = _HEAD_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = _BORDER
    for row in rows:
        ws.append([row.get(k) if row.get(k) is not None else "" for k in KEYS])
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.font = _BODY_FONT
            cell.alignment = Alignment(horizontal="right", vertical="top", wrap_text=True)
            cell.border = _BORDER
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions


def build(date: str, day_rows: list[dict], year_rows: list[dict], totals: dict,
          by_country: list[dict], out_path: str) -> str:
    wb = Workbook()

    ws_day = wb.active
    ws_day.title = f"وقائع {date}"
    _sheet(ws_day, day_rows)

    ws_year = wb.create_sheet("كل السنة")
    _sheet(ws_year, year_rows)

    ws_sum = wb.create_sheet("ملخص")
    ws_sum.sheet_view.rightToLeft = True
    ws_sum.append(["ملخص سنة " + date[:4]])
    ws_sum["A1"].font = Font(name="Arial", bold=True, size=14)
    ws_sum.append([])
    for label, key in [("عدد الوقائع", "incidents"), ("إجمالي القتلى", "killed"),
                       ("إجمالي المصابين", "injured"), ("عدد الدول", "countries"),
                       ("وقائع بلينك مصدر", "with_source")]:
        ws_sum.append([label, totals.get(key, 0)])
    ws_sum.append([])
    ws_sum.append(["الدولة", "عدد الوقائع", "القتلى", "المصابين"])
    for cell in ws_sum[ws_sum.max_row]:
        cell.font = _HEAD_FONT
        cell.fill = _HEAD_FILL
    for c in by_country:
        ws_sum.append([c.get("country"), c.get("incidents"), c.get("killed"), c.get("injured")])
    for row in ws_sum.iter_rows(min_row=1):
        for cell in row:
            if not (cell.font and cell.font.bold):
                cell.font = Font(name="Arial", size=11)
            cell.alignment = Alignment(horizontal="right")
    ws_sum.column_dimensions["A"].width = 28
    for col in "BCD":
        ws_sum.column_dimensions[col].width = 14

    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    wb.save(out_path)
    return out_path
