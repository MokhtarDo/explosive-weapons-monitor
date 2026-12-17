"""تقرير Word على شكل «بطاقة كاملة» لكل واقعة (مش جدول).

كل بطاقة فيها: التاريخ، الدولة، المكان، الطرف المنسوب، نوع الذخيرة، طريقة الإطلاق،
القتلى، المصابين، اللي اتضرر، الوصف، والمصدر باللينك الكامل مكتوب كامل.
"""
from __future__ import annotations

import os
from datetime import datetime

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm, Pt, RGBColor

from .docx_helpers import add_hyperlink, add_paragraph, set_section_rtl

FIELDS = [
    ("التاريخ", "date"),
    ("الدولة", "country"),
    ("المكان", "location"),
    ("الطرف المنسوب", "party"),
    ("نوع الذخيرة", "munition"),
    ("طريقة الإطلاق", "delivery"),
    ("القتلى", "killed"),
    ("المصابين", "injured"),
    ("اللي اتضرر", "impact"),
]


def build(date: str, rows: list[dict], totals: dict, by_country: list[dict], cfg: dict,
          out_path: str, title_ar: str, subtitle_ar: str = "") -> str:
    rep = cfg.get("report", {})
    font = rep.get("font_name", "Arial")
    h_size = rep.get("heading_size", 16)
    b_size = rep.get("body_size", 14)

    doc = Document()
    section = doc.sections[0]
    set_section_rtl(section)
    section.left_margin = Cm(1.8)
    section.right_margin = Cm(1.8)
    section.top_margin = Cm(1.5)
    section.bottom_margin = Cm(1.5)
    doc.styles["Normal"].font.name = font
    doc.styles["Normal"].font.size = Pt(b_size)

    # ---------- الرأس ----------
    add_paragraph(doc, title_ar, size=h_size + 4, bold=True, font=font, align=WD_ALIGN_PARAGRAPH.CENTER)
    if subtitle_ar:
        add_paragraph(doc, subtitle_ar, size=b_size - 2, font=font, align=WD_ALIGN_PARAGRAPH.CENTER,
                      color=RGBColor(0x55, 0x55, 0x55))
    add_paragraph(doc, f"تقرير يوم {date}", size=h_size, bold=True, font=font,
                  align=WD_ALIGN_PARAGRAPH.CENTER)
    add_paragraph(
        doc,
        f"وقائع اليوم: {totals.get('day_incidents', 0)} — قتلى: {totals.get('day_killed', 0)} — "
        f"مصابين: {totals.get('day_injured', 0)} — دول: {totals.get('day_countries', 0)}",
        size=b_size, font=font,
    )
    add_paragraph(
        doc,
        f"العداد التراكمي لسنة {date[:4]}: {totals.get('year_incidents', 0)} واقعة، "
        f"{totals.get('year_killed', 0)} قتيل، {totals.get('year_injured', 0)} مصاب، "
        f"في {totals.get('year_countries', 0)} دولة.",
        size=b_size, font=font,
    )
    if by_country:
        counts = " | ".join(f"{c.get('country')} {c.get('incidents')}" for c in by_country if c.get("incidents"))
        add_paragraph(doc, f"عداد الدول: {counts}", size=b_size - 2, font=font)
    add_paragraph(
        doc,
        f"آخر تحديث: {datetime.now().strftime('%Y-%m-%d %H:%M')} — إعداد آلي من مصادر مفتوحة، "
        "كل واقعة بلينك مصدرها كامل. الخانة الفاضية معناها إن المصدر مذكرش الرقم.",
        size=b_size - 4, font=font, color=RGBColor(0x44, 0x44, 0x44),
    )

    # ---------- البطاقات ----------
    for i, row in enumerate(rows, start=1):
        head = f"{i}) {row.get('country') or 'غير محدد'}"
        if row.get("location") and row.get("location") != "غير محدد":
            head += f" — {row['location']}"
        head += f" — {row.get('date', '')}"
        head_p = add_paragraph(doc, head, size=h_size, bold=True, font=font)
        head_p.paragraph_format.space_before = Pt(14)
        head_p.paragraph_format.keep_with_next = True

        for label, key in FIELDS:
            value = row.get(key)
            if key in ("killed", "injured"):
                value = value if value is not None else "غير مسجل"
            value = value if value not in (None, "") else "غير محدد"
            add_paragraph(doc, f"{label}: {value}", size=b_size, font=font)

        desc = row.get("description") or row.get("title") or ""
        add_paragraph(doc, f"الوصف: {desc}", size=b_size, font=font)

        url = row.get("url") or ""
        add_paragraph(doc, f"المصدر: {row.get('source_name') or 'غير محدد'}", size=b_size, font=font)
        if url:
            # اللينك الكامل مكتوب كنص، وكمان قابل للضغط
            p = doc.add_paragraph()
            run = p.add_run("اللينك: ")
            from .docx_helpers import rtl_paragraph
            rtl_paragraph(p, size=b_size - 2, font=font)
            add_hyperlink(p, url, url, size=b_size - 2, font=font)

    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    doc.save(out_path)
    return out_path
