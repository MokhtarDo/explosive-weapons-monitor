"""تقرير Word عربي في جدول: أعمدة الوقائع كاملة + لينك المصدر الكامل ظاهر وقابل للضغط.

- صفحة أفقية (landscape) عشان الأعمدة تدخل.
- رأس الجدول بيتكرر في كل صفحة.
- صفوف مرتبة بالتاريخ.
- لو الوقائع كتير، بيتقسم جداول شهرية (جدول لكل شهر) بدل ما يتقطع.
"""
from __future__ import annotations

import os
from urllib.parse import unquote

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from .docx_helpers import add_hyperlink, add_paragraph, rtl_paragraph, set_section_rtl, shade_cell, table_rtl

COLS = ["التاريخ", "الدولة", "المكان", "الطرف", "نوع الذخيرة", "قتلى", "مصابين", "الأثر", "المصدر"]
WIDTHS_CM = [2.6, 1.9, 2.1, 2.5, 2.5, 1.2, 1.9, 4.6, 8.0]
MONTH_NAMES = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
               "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]


def _repeat_header(row) -> None:
    """رأس الجدول يتكرر في كل صفحة."""
    tr_pr = row._tr.get_or_add_trPr()
    header = OxmlElement("w:tblHeader")
    header.set(qn("w:val"), "true")
    tr_pr.append(header)


def _row_values(row: dict) -> list[str]:
    return [
        row.get("date", ""),
        row.get("country", ""),
        row.get("location", ""),
        row.get("party", ""),
        row.get("munition", ""),
        row.get("killed") if row.get("killed") is not None else "-",
        row.get("injured") if row.get("injured") is not None else "-",
        (row.get("impact") or "")[:130],
    ]


def _fix_layout(table, widths_cm: list[float]) -> None:
    """تثبيت عرض الأعمدة (layout ثابت) عشان الوورد والليربيفيس يحترموا العروض."""
    tbl = table._tbl
    tbl_pr = tbl.tblPr
    for tag in ("w:tblLayout", "w:tblW"):
        for el in tbl_pr.findall(qn(tag)):
            tbl_pr.remove(el)
    layout = OxmlElement("w:tblLayout")
    layout.set(qn("w:type"), "fixed")
    tbl_pr.append(layout)
    total = int(sum(widths_cm) * 567)  # cm -> twips
    tbl_w = OxmlElement("w:tblW")
    tbl_w.set(qn("w:type"), "dxa")
    tbl_w.set(qn("w:w"), str(total))
    tbl_pr.append(tbl_w)
    grid = tbl.find(qn("w:tblGrid"))
    if grid is not None:
        for gc, w in zip(grid.findall(qn("w:gridCol")), widths_cm):
            gc.set(qn("w:w"), str(int(w * 567)))
    for row in table.rows:
        for cell, w in zip(row.cells, widths_cm):
            cell.width = Cm(w)
            tc_pr = cell._tc.get_or_add_tcPr()
            for el in tc_pr.findall(qn("w:tcW")):
                tc_pr.remove(el)
            tc_w = OxmlElement("w:tcW")
            tc_w.set(qn("w:type"), "dxa")
            tc_w.set(qn("w:w"), str(int(w * 567)))
            tc_pr.append(tc_w)


def _add_table(doc, rows: list[dict], font: str, b_size: int) -> None:
    table = doc.add_table(rows=1, cols=len(COLS))
    table.style = "Table Grid"
    table.autofit = False
    table_rtl(table)

    header = table.rows[0]
    for i, head in enumerate(COLS):
        cell = header.cells[i]
        cell.width = Cm(WIDTHS_CM[i])
        cell.text = ""
        p = cell.paragraphs[0]
        p.add_run(head)
        rtl_paragraph(p, size=7.5, bold=True, font=font, align=WD_ALIGN_PARAGRAPH.CENTER)
        shade_cell(cell)
    _repeat_header(header)

    for row in rows:
        new_row = table.add_row()
        tr_pr = new_row._tr.get_or_add_trPr()
        cant = OxmlElement("w:cantSplit")  # الصف ميتقسمش بين صفحتين
        tr_pr.append(cant)
        cells = new_row.cells
        for i, val in enumerate(_row_values(row)):
            cells[i].width = Cm(WIDTHS_CM[i])
            cells[i].text = ""
            p = cells[i].paragraphs[0]
            p.add_run(str(val))
            rtl_paragraph(p, size=b_size - 6, font=font, align=WD_ALIGN_PARAGRAPH.RIGHT)
        # خلية المصدر: اسم المصدر + اللينك الكامل ظاهر وقابل للضغط
        cell = cells[-1]
        cell.width = Cm(WIDTHS_CM[-1])
        cell.text = ""
        p = cell.paragraphs[0]
        p.add_run(str(row.get("source_name") or ""))
        rtl_paragraph(p, size=b_size - 5, font=font)
        url = row.get("url") or ""
        if url:
            p2 = cell.add_paragraph()
            # بنعرض اللينك مفكوك التشفير عشان يبقى مفهوم، والهدف اللي بيتضغط عليه هو اللينك الأصلي
            shown = unquote(url)
            display = "\u200b".join(shown[i:i + 40] for i in range(0, len(shown), 40))
            add_hyperlink(p2, url, display, size=b_size - 8 if len(shown) > 90 else b_size - 7, font=font)

    _fix_layout(table, WIDTHS_CM)


def build(date: str, rows: list[dict], totals: dict, by_country: list[dict],
          sources: list[dict], cfg: dict, out_path: str, title_ar: str = "",
          subtitle_ar: str = "", scope_ar: str = "",
          restored: list[dict] | None = None, verify_counts: dict | None = None,
          pending: list[dict] | None = None, period_word: str = "اليوم",
          period_title: str = "", day_notes: list[str] | None = None) -> str:
    rep = cfg.get("report", {})
    font = rep.get("font_name", "Arial")
    h_size = rep.get("heading_size", 16)
    b_size = rep.get("body_size", 14)

    doc = Document()
    section = doc.sections[0]
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width, section.page_height = section.page_height, section.page_width
    set_section_rtl(section)
    for attr in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
        setattr(section, attr, Cm(1.2))
    doc.styles["Normal"].font.name = font
    doc.styles["Normal"].font.size = Pt(b_size)

    # ---------- الرأس والعدادات ----------
    add_paragraph(doc, title_ar or rep.get("main_title_ar", "رصد يومي لوقائع الأسلحة المتفجرة"),
                  size=h_size + 2, bold=True, font=font, align=WD_ALIGN_PARAGRAPH.CENTER)
    if subtitle_ar:
        add_paragraph(doc, subtitle_ar, size=b_size - 2, font=font, align=WD_ALIGN_PARAGRAPH.CENTER,
                      color=RGBColor(0x55, 0x55, 0x55))
    add_paragraph(doc, period_title or f"تقرير يوم {date}", size=h_size, bold=True, font=font,
                  align=WD_ALIGN_PARAGRAPH.CENTER)
    scope = f" ({scope_ar})" if scope_ar else ""
    add_paragraph(
        doc,
        f"وقائع {period_word}{scope}: {totals.get('day_incidents', 0)} — قتلى {period_word}{scope}: "
        f"{totals.get('day_killed', 0)} — مصابين {period_word}{scope}: {totals.get('day_injured', 0)} — "
        f"دول {period_word}{scope}: {totals.get('day_countries', 0)}",
        size=b_size, font=font,
    )
    for _note in (day_notes or []):
        add_paragraph(doc, "ملاحظة: " + _note, size=b_size - 2, font=font,
                      color=RGBColor(0x77, 0x33, 0x00))
    add_paragraph(
        doc,
        f"العداد التراكمي{scope} لسنة {date[:4]}: {totals.get('year_incidents', 0)} واقعة، "
        f"{totals.get('year_killed', 0)} قتيل، {totals.get('year_injured', 0)} مصاب، "
        f"في {totals.get('year_countries', 0)} دولة.",
        size=b_size, font=font,
    )
    known = [c for c in by_country if c.get("incidents") and (c.get("country_code") or "").strip()
             and c.get("country") not in ("غير محدد", "")]
    unknown_n = sum(c.get("incidents", 0) for c in by_country
                    if not (c.get("country_code") or "").strip() or c.get("country") in ("غير محدد", ""))
    if known:
        counts = " | ".join(f"{c.get('country')} {c.get('incidents')}" for c in known)
        add_paragraph(doc, f"عداد الدول: {counts}", size=b_size - 2, font=font)
    if unknown_n:
        add_paragraph(doc, f"وقائع بدون بلد محدد: {unknown_n} (مش محسوبة في عداد الدول)",
                      size=b_size - 2, font=font)
    add_paragraph(
        doc,
        "كل صف فيه لينك مصدره كامل وظاهر. الخانة الفاضية معناها إن المصدر مذكرش الرقم. "
        "نوع الذخيرة المكتوب جنبه «(مستنتجة)» معناه إن المصدر ذكر طريقة الإطلاق بس.",
        size=b_size - 4, font=font, color=RGBColor(0x44, 0x44, 0x44),
    )

    if verify_counts:
        add_paragraph(
            doc,
            f"مراجعة المصادر: {verify_counts.get('verified', 0)} واقعة مطابقة لمصدرها، "
            f"{verify_counts.get('corrected', 0)} اتصحّحت من المصدر، "
            f"{verify_counts.get('source_blocked', 0)} مطابقة لملخص المصدر وصفحتها رفضت الطلب (محسوبة ومعلّمة)، "
            f"{verify_counts.get('needs_review', 0)} محتاجة مراجعة (مش محسوبة في العدادات)، "
            f"{verify_counts.get('removed', 0)} اتشالت لسبب موثق.",
            size=b_size - 2, font=font,
        )
    if restored:
        add_paragraph(doc, f"اللي رجع النهاردة: {len(restored)} واقعة قديمة دخلت أو اترجعت بتاريخها الأصلي",
                      size=h_size, bold=True, font=font)
        _add_table(doc, restored, font, b_size)

    # ---------- الجدول (شهري لو كتير) ----------
    rows = sorted(rows, key=lambda r: (r.get("date") or "", r.get("country") or ""))
    if not rows:
        add_paragraph(doc, "مفيش وقائع مطابقة في الفترة دي.", size=b_size, font=font)
    elif len(rows) > 300:
        groups: dict[str, list[dict]] = {}
        for r in rows:
            groups.setdefault((r.get("date") or "")[:7], []).append(r)
        for month in sorted(groups):
            try:
                label = f"{MONTH_NAMES[int(month[5:7]) - 1]} {month[:4]}"
            except (ValueError, IndexError):
                label = month
            add_paragraph(doc, f"شهر {label} — {len(groups[month])} واقعة", size=h_size, bold=True, font=font)
            _add_table(doc, groups[month], font, b_size)
    else:
        _add_table(doc, rows, font, b_size)

    if pending:
        add_paragraph(doc, f"وقائع محتاجة مراجعة (مش محسوبة في العدادات): {len(pending)} واقعة",
                      size=h_size, bold=True, font=font)
        add_paragraph(doc, "دي وقائع المصدر بتاعها مفتوحش آليًا (403/429) أو الحقول مش مذكورة في نصه. "
                           "محتاجة مراجعة يدوية قبل ما تتحسب.",
                      size=b_size - 4, font=font)
        pcols = ["التاريخ", "الدولة", "المكان", "قتلى", "مصابين", "سبب المراجعة", "المصدر"]
        pwid = [2.4, 2.0, 2.2, 1.1, 1.3, 6.5, 9.8]
        pt = doc.add_table(rows=1, cols=len(pcols))
        pt.style = "Table Grid"
        pt.autofit = False
        table_rtl(pt)
        for i, head in enumerate(pcols):
            cell = pt.rows[0].cells[i]
            cell.text = ""
            cell.paragraphs[0].add_run(head)
            rtl_paragraph(cell.paragraphs[0], size=b_size - 5, bold=True, font=font,
                          align=WD_ALIGN_PARAGRAPH.CENTER)
            shade_cell(cell)
        _repeat_header(pt.rows[0])
        for row in pending:
            cells = pt.add_row().cells
            vals = [row.get("date", ""), row.get("country", ""), row.get("location", ""),
                    row.get("killed") if row.get("killed") is not None else "-",
                    row.get("injured") if row.get("injured") is not None else "-",
                    (row.get("verify_note") or "")[:120], ""]
            for i, val in enumerate(vals[:-1]):
                cells[i].text = ""
                cells[i].paragraphs[0].add_run(str(val))
                rtl_paragraph(cells[i].paragraphs[0], size=b_size - 5, font=font)
            cells[-1].text = ""
            url = row.get("url") or ""
            if url:
                shown = unquote(url)
                add_hyperlink(cells[-1].paragraphs[0], url,
                              "\u200b".join(shown[i:i + 40] for i in range(0, len(shown), 40)),
                              size=b_size - 8, font=font)
        _fix_layout(pt, pwid)

    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    doc.save(out_path)
    return out_path
