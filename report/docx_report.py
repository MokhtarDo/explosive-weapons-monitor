"""تقرير Word عربي يومي: عنوان 16، نص 14، جدول الوقائع بالمصادر."""
from __future__ import annotations

import os

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt, RGBColor, Cm

from .docx_helpers import add_hyperlink, add_paragraph, rtl_paragraph, set_section_rtl, shade_cell, table_rtl

COLS = ["التاريخ", "الدولة", "المكان", "الطرف المنسوب", "نوع الذخيرة", "طريقة الإطلاق",
        "القتلى", "المصابين", "اللي اتضرر", "المصدر"]


def build(date: str, rows: list[dict], totals: dict, by_country: list[dict],
          sources: list[dict], cfg: dict, out_path: str) -> str:
    rep = cfg.get("report", {})
    font = rep.get("font_name", "Arial")
    h_size = rep.get("heading_size", 16)
    b_size = rep.get("body_size", 14)

    doc = Document()
    section = doc.sections[0]
    # صفحة عرضية عشان جدول الوقائع (10 أعمدة) يبان مرتاح
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width, section.page_height = section.page_height, section.page_width
    set_section_rtl(section)
    section.left_margin = Cm(1.2)
    section.right_margin = Cm(1.2)
    section.top_margin = Cm(1.2)
    section.bottom_margin = Cm(1.2)
    style = doc.styles["Normal"]
    style.font.name = font
    style.font.size = Pt(b_size)

    # العنوان
    add_paragraph(doc, rep.get("main_title_ar", "رصد يومي لوقائع الأسلحة المتفجرة"),
                  size=h_size + 4, bold=True, font=font, align=WD_ALIGN_PARAGRAPH.CENTER)
    add_paragraph(doc, f"تقرير يوم {date}", size=h_size, bold=True, font=font,
                  align=WD_ALIGN_PARAGRAPH.CENTER)
    add_paragraph(doc, rep.get("org_line_ar", ""), size=b_size - 2, font=font,
                  align=WD_ALIGN_PARAGRAPH.CENTER, color=RGBColor(0x55, 0x55, 0x55))

    # ملخص اليوم
    add_paragraph(doc, "ملخص اليوم", size=h_size, bold=True, font=font)
    add_paragraph(
        doc,
        f"عدد الوقائع: {totals.get('day_incidents', 0)} — إجمالي القتلى: {totals.get('day_killed', 0)} — "
        f"إجمالي المصابين: {totals.get('day_injured', 0)} — عدد الدول: {totals.get('day_countries', 0)}",
        size=b_size, font=font,
    )
    add_paragraph(
        doc,
        f"العداد التراكمي لسنة {date[:4]}: {totals.get('year_incidents', 0)} واقعة، "
        f"{totals.get('year_killed', 0)} قتيل، {totals.get('year_injured', 0)} مصاب، "
        f"في {totals.get('year_countries', 0)} دولة.",
        size=b_size, font=font,
    )
    add_paragraph(
        doc,
        "ملاحظة منهجية: كل واقعة في التقرير ليها لينك مصدر ظاهر. الأرقام بتتسجل زي ما المصدر "
        "قالها بالحرف؛ لو المصدر مذكرش رقم القتلى أو المصابين الخانة بتفضل فاضية ومفيش تخمين. "
        "نوع الذخيرة لو مش مذكور صريح بيتكتب جنبه «مستنتجة من طريقة الإطلاق».",
        size=b_size - 2, font=font, color=RGBColor(0x44, 0x44, 0x44),
    )

    # توزيع الدول
    if by_country:
        add_paragraph(doc, "توزيع الوقائع على الدول (اليوم)", size=h_size, bold=True, font=font)
        t = doc.add_table(rows=1, cols=4)
        t.style = "Table Grid"
        table_rtl(t)
        for i, head in enumerate(["الدولة", "عدد الوقائع", "القتلى", "المصابين"]):
            cell = t.rows[0].cells[i]
            cell.text = ""
            p = cell.paragraphs[0]
            p.add_run(head)
            rtl_paragraph(p, size=b_size - 2, bold=True, font=font, align=WD_ALIGN_PARAGRAPH.CENTER)
            shade_cell(cell)
        for c in by_country:
            cells = t.add_row().cells
            for i, val in enumerate([c.get("country", ""), c.get("incidents", 0), c.get("killed", 0), c.get("injured", 0)]):
                cells[i].text = ""
                p = cells[i].paragraphs[0]
                p.add_run(str(val))
                rtl_paragraph(p, size=b_size - 2, font=font, align=WD_ALIGN_PARAGRAPH.CENTER)

    # جدول الوقائع
    add_paragraph(doc, "جدول الوقائع", size=h_size, bold=True, font=font)
    # توضيح معنى «مستنتجة» قبل الجدول
    add_paragraph(doc, "(مستنتجة) = المصدر ذكر طريقة الإطلاق بس، فنوع الذخيرة مستنتج منها، مش منسوب للمصدر.",
                  size=b_size - 4, font=font, color=RGBColor(0x44, 0x44, 0x44))
    if not rows:
        add_paragraph(doc, "مفيش وقائع مطابقة للمعايير في اليوم ده.", size=b_size, font=font)
    else:
        table = doc.add_table(rows=1, cols=len(COLS))
        table.style = "Table Grid"
        table.autofit = False
        table_rtl(table)
        widths_cm = [2.2, 2.2, 2.4, 3.0, 3.2, 2.6, 1.4, 1.6, 3.2, 4.6]
        for row in table.rows:
            for i, w in enumerate(widths_cm):
                row.cells[i].width = Cm(w)
        for i, head in enumerate(COLS):
            cell = table.rows[0].cells[i]
            cell.text = ""
            p = cell.paragraphs[0]
            p.add_run(head)
            rtl_paragraph(p, size=b_size - 3, bold=True, font=font, align=WD_ALIGN_PARAGRAPH.CENTER)
            shade_cell(cell)
        for row in rows:
            cells = table.add_row().cells
            values = [
                row.get("date", ""), row.get("country", ""), row.get("location", ""),
                row.get("party", ""), row.get("munition", ""), row.get("delivery", ""),
                row.get("killed") if row.get("killed") is not None else "-",
                row.get("injured") if row.get("injured") is not None else "-",
                row.get("impact", ""),
            ]
            for i, val in enumerate(values):
                cells[i].text = ""
                p = cells[i].paragraphs[0]
                p.add_run(str(val))
                rtl_paragraph(p, size=b_size - 4, font=font, align=WD_ALIGN_PARAGRAPH.RIGHT)
            # خلية المصدر: اسم المصدر + لينك
            cells[-1].text = ""
            p = cells[-1].paragraphs[0]
            p.add_run(f"{row.get('source_name', '')} ")
            rtl_paragraph(p, size=b_size - 4, font=font)
            if row.get("url"):
                add_hyperlink(p, row["url"], "فتح المصدر", size=b_size - 4, font=font)

    # حالة المصادر
    if sources:
        add_paragraph(doc, "حالة المصادر في دورة اليوم", size=h_size, bold=True, font=font)
        t2 = doc.add_table(rows=1, cols=3)
        t2.style = "Table Grid"
        table_rtl(t2)
        for i, head in enumerate(["المصدر", "الحالة", "عدد الأخبار"]):
            cell = t2.rows[0].cells[i]
            cell.text = ""
            p = cell.paragraphs[0]
            p.add_run(head)
            rtl_paragraph(p, size=b_size - 2, bold=True, font=font, align=WD_ALIGN_PARAGRAPH.CENTER)
            shade_cell(cell)
        for s in sources:
            cells = t2.add_row().cells
            for i, val in enumerate([s.get("source", ""), s.get("status", ""), s.get("count", 0)]):
                cells[i].text = ""
                p = cells[i].paragraphs[0]
                p.add_run(str(val))
                rtl_paragraph(p, size=b_size - 3, font=font, align=WD_ALIGN_PARAGRAPH.CENTER)

    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    doc.save(out_path)
    return out_path
