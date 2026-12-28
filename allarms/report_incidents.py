"""تقرير يومي مستقل لكل يوم: reports/YYYY-MM-DD.docx و reports/YYYY-MM-DD.pdf.

- الـdocx بيتعمل بـ python-docx.
- الـpdf بيتعمل بتحويل الـdocx بـ LibreOffice لو موجود، وإلا بـ reportlab
  (مع دعم العربي)، وإلا بنرجّع تحذير واضح.
- التقرير فيه ملخص فوق (الفئات، القتلى، المصابين، الدول) وبعده جدول الحوادث.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from .config_legacy import CATEGORIES, REPORTS_DIR, UNKNOWN, VERIFIED
from .incidents import IncidentStore, to_int, today_iso

# عرض كل عمود بالسنتيمتر (ورقة عرضية A4 = مساحة قابلة للاستخدام ~26.7 سم)
REPORT_WIDTHS = [1.7, 1.8, 1.9, 1.9, 1.9, 1.9, 1.8, 1.9, 1.0, 1.1, 1.6, 1.8, 4.2, 3.2]

REPORT_COLUMNS = [
    ("incident_date", "التاريخ"),
    ("country", "الدولة"),
    ("place", "المكان"),
    ("category", "الفئة"),
    ("weapon_type", "السلاح"),
    ("party", "الجهة"),
    ("target", "الهدف"),
    ("case_type", "نوع الحالة"),
    ("killed", "القتلى"),
    ("injured", "المصابين"),
    ("verification", "التحقق"),
    ("source_name", "المصدر"),
    ("description", "الوصف"),
    ("source_url", "اللينك"),
]

NOTE = (
    "ملاحظة: الأرقام من المصادر المذكورة في عمود المصدر، و«غير مسجل» معناها "
    "إن المعلومة مش مذكورة في المصدر. التقرير آلي ومحتاج مراجعة بشرية قبل أي نشر."
)


def summarize(rows: list[dict]) -> dict:
    """ملخص التقرير: لكل فئة عدد، والقتلى والمصابين والدول."""
    accepted = [r for r in rows if r.get("verification") == VERIFIED]
    by_category = []
    for category in CATEGORIES:
        group = [r for r in accepted if r.get("category") == category]
        if group:
            by_category.append(
                {
                    "category": category,
                    "incidents": len(group),
                    "killed": sum(to_int(r.get("killed")) or 0 for r in group),
                    "injured": sum(to_int(r.get("injured")) or 0 for r in group),
                }
            )
    countries = sorted(
        {r.get("country", UNKNOWN) for r in rows if r.get("country") not in ("", UNKNOWN)}
    )
    return {
        "total": len(rows),
        "accepted": len(accepted),
        "pending": len(rows) - len(accepted),
        "killed": sum(to_int(r.get("killed")) or 0 for r in accepted),
        "injured": sum(to_int(r.get("injured")) or 0 for r in accepted),
        "civilian_killed": sum(to_int(r.get("civilian_killed")) or 0 for r in accepted),
        "civilian_injured": sum(to_int(r.get("civilian_injured")) or 0 for r in accepted),
        "by_category": by_category,
        "countries": countries,
    }


def report_paths(day: str) -> tuple[Path, Path]:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    return REPORTS_DIR / f"{day}.docx", REPORTS_DIR / f"{day}.pdf"


# ---------- DOCX ----------
def build_docx(store: IncidentStore, day: str, path: Path) -> Path:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm

    rows = store.rows_on(day)
    summary = summarize(rows)

    doc = Document()
    # ورقة عرضية عشان جدول الحوادث يبان من غير تقطيع
    from docx.enum.section import WD_ORIENT

    section = doc.sections[0]
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width, section.page_height = section.page_height, section.page_width
    section.left_margin = section.right_margin = Cm(1.2)
    section.top_margin = section.bottom_margin = Cm(1.2)

    heading = doc.add_heading(f"تقرير حوادث الأسلحة — {day}", level=1)
    heading.alignment = WD_ALIGN_PARAGRAPH.RIGHT

    meta = doc.add_paragraph(
        f"تاريخ الإنشاء: {today_iso()} — إجمالي الحوادث: {summary['total']} "
        f"(مقبول: {summary['accepted']} / معلّق للمراجعة: {summary['pending']})"
    )
    meta.alignment = WD_ALIGN_PARAGRAPH.RIGHT

    doc.add_heading("الملخص", level=2).alignment = WD_ALIGN_PARAGRAPH.RIGHT
    table = doc.add_table(rows=1, cols=4)
    table.style = "Table Grid"
    for i, label in enumerate(("الفئة", "عدد الحوادث", "القتلى", "المصابين")):
        table.rows[0].cells[i].text = label
    _set_widths(table, [8.0, 4.0, 4.0, 4.0])
    for item in summary["by_category"]:
        cells = table.add_row().cells
        cells[0].text = item["category"]
        cells[1].text = str(item["incidents"])
        cells[2].text = str(item["killed"])
        cells[3].text = str(item["injured"])
    _make_rtl(table)

    totals = doc.add_paragraph(
        f"القتلى: {summary['killed']} — المصابين: {summary['injured']} — "
        f"منهم مدنيون: قتلى {summary['civilian_killed']} / مصابين {summary['civilian_injured']}\n"
        f"الدول: {('، '.join(summary['countries'])) or UNKNOWN}"
    )
    totals.alignment = WD_ALIGN_PARAGRAPH.RIGHT

    doc.add_heading("الحوادث", level=2).alignment = WD_ALIGN_PARAGRAPH.RIGHT
    if not rows:
        doc.add_paragraph("مفيش حوادث مسجلة في اليوم ده.")
    else:
        incidents = doc.add_table(rows=1, cols=len(REPORT_COLUMNS))
        incidents.style = "Table Grid"
        incidents.autofit = False
        for i, (_, label) in enumerate(REPORT_COLUMNS):
            incidents.rows[0].cells[i].text = label
        for row in rows:
            cells = incidents.add_row().cells
            for i, (key, _) in enumerate(REPORT_COLUMNS):
                if key == "source_url":
                    url = str(row.get("source_url", "") or "").strip()
                    cells[i].text = ""
                    if url and url != UNKNOWN:
                        _add_link(cells[i].paragraphs[0], url, url)
                    else:
                        cells[i].text = UNKNOWN
                else:
                    cells[i].text = str(row.get(key, UNKNOWN))
        _set_widths(incidents, REPORT_WIDTHS)
        _shrink_font(incidents, 7)
        _make_rtl(incidents)

    doc.add_paragraph("")
    note = doc.add_paragraph(NOTE)
    note.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    doc.save(str(path))
    return path


def _add_link(paragraph, url: str, text: str, size_pt: float = 6.5) -> None:
    """لينك حقيقي قابل للضغط جوه خلية الجدول."""
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    r_id = paragraph.part.relate_to(url, RT.HYPERLINK, is_external=True)
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), r_id)
    run = OxmlElement("w:r")
    run_pr = OxmlElement("w:rPr")
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "0563C1")
    run_pr.append(color)
    underline = OxmlElement("w:u")
    underline.set(qn("w:val"), "single")
    run_pr.append(underline)
    size = OxmlElement("w:sz")
    size.set(qn("w:val"), str(int(size_pt * 2)))
    run_pr.append(size)
    run.append(run_pr)
    node = OxmlElement("w:t")
    node.text = text or url
    run.append(node)
    hyperlink.append(run)
    paragraph._p.append(hyperlink)


def _set_widths(table, widths_cm: list[float]) -> None:
    """تثبيت عرض الأعمدة عشان الكلام مايتقطعش حرف حرف."""
    from docx.shared import Cm

    for row in table.rows:
        for index, cell in enumerate(row.cells):
            if index < len(widths_cm):
                cell.width = Cm(widths_cm[index])


def _shrink_font(table, size_pt: int) -> None:
    from docx.shared import Pt

    for row in table.rows:
        for cell in row.cells:
            for paragraph in cell.paragraphs:
                for run in paragraph.runs:
                    run.font.size = Pt(size_pt)


def _make_rtl(table) -> None:
    """يخلي اتجاه الجدول من اليمين للشمال في Word."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    tbl_pr = table._tbl.tblPr
    bidi = OxmlElement("w:bidiVisual")
    tbl_pr.append(bidi)


# ---------- PDF ----------
def _soffice() -> str | None:
    for name in ("soffice", "libreoffice"):
        found = shutil.which(name)
        if found:
            return found
    return None


def build_pdf(store: IncidentStore, day: str, docx_path: Path, pdf_path: Path) -> tuple[Path | None, str | None]:
    """بيرجّع (مسار الـPDF أو None، تحذير أو None)."""
    binary = _soffice()
    if binary:
        try:
            subprocess.run(
                [binary, "--headless", "--convert-to", "pdf", "--outdir",
                 str(pdf_path.parent), str(docx_path)],
                check=True, capture_output=True, timeout=180,
            )
            if pdf_path.exists():
                return pdf_path, None
        except (subprocess.SubprocessError, OSError):
            pass  # بنكمل على reportlab

    try:
        _pdf_with_reportlab(store, day, pdf_path)
        return pdf_path, None
    except Exception as exc:  # مش هنوقف التقرير بسبب الـPDF
        return None, f"الـPDF مش اتعمل: {type(exc).__name__}: {exc}"


FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "C:/Windows/Fonts/tahoma.ttf",
    "/Library/Fonts/Arial Unicode.ttf",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
]


def _find_font() -> str | None:
    for candidate in FONT_CANDIDATES:
        if Path(candidate).exists():
            return candidate
    for pattern in ("*Arabic*.ttf", "*arabic*.ttf"):
        matches = list(Path("/usr/share/fonts").rglob(pattern))
        if matches:
            return str(matches[0])
    return None


def _pdf_with_reportlab(store: IncidentStore, day: str, pdf_path: Path) -> None:
    """خطة بديلة: PDF مباشر بـ reportlab مع تشكيل عربي صحيح."""
    import arabic_reshaper
    from bidi.algorithm import get_display
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    font_path = _find_font()
    if not font_path:
        raise RuntimeError("مفيش خط عربي على الجهاز (سطّب Noto Sans Arabic أو استخدم LibreOffice)")

    pdfmetrics.registerFont(TTFont("Arabic", font_path))
    styles = getSampleStyleSheet()
    body = ParagraphStyle("ar", parent=styles["Normal"], fontName="Arabic",
                          fontSize=9, leading=14, alignment=2)
    title = ParagraphStyle("art", parent=body, fontSize=15, leading=22)

    def ar(text) -> str:
        return get_display(arabic_reshaper.reshape(str(text)))

    rows = store.rows_on(day)
    summary = summarize(rows)
    story = [Paragraph(ar(f"تقرير حوادث الأسلحة — {day}"), title), Spacer(1, 8)]
    story.append(Paragraph(ar(
        f"إجمالي الحوادث: {summary['total']} (مقبول: {summary['accepted']} / "
        f"معلّق: {summary['pending']}) — القتلى: {summary['killed']} — "
        f"المصابين: {summary['injured']}"), body))
    story.append(Paragraph(ar("الدول: " + ("، ".join(summary["countries"]) or UNKNOWN)), body))
    story.append(Spacer(1, 10))

    data = [[ar("الفئة"), ar("عدد"), ar("قتلى"), ar("مصابين")]]
    for item in summary["by_category"]:
        data.append([ar(item["category"]), item["incidents"], item["killed"], item["injured"]])
    table = Table(data, colWidths=[160, 50, 50, 60])
    table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("BACKGROUND", (0, 0), (-1, 0), colors.whitesmoke),
        ("FONTNAME", (0, 0), (-1, -1), "Arabic"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
    ]))
    story.append(table)
    story.append(Spacer(1, 14))

    for row in rows:
        mark = "" if row.get("verification") == VERIFIED else "⚠ "
        head = f"{mark}{row.get('incident_date', UNKNOWN)} — {row.get('country', UNKNOWN)} / {row.get('place', UNKNOWN)}"
        story.append(Paragraph(ar(head), body))
        story.append(Paragraph(ar(f"[{row.get('category', UNKNOWN)}] {row.get('description', UNKNOWN)}"), body))
        story.append(Paragraph(ar(
            f"السلاح: {row.get('weapon_type', UNKNOWN)} — الجهة: {row.get('party', UNKNOWN)} — "
            f"قتلى: {row.get('killed', UNKNOWN)} — مصابين: {row.get('injured', UNKNOWN)} — "
            f"التحقق: {row.get('verification', UNKNOWN)}"), body))
        story.append(Paragraph(ar(f"المصدر: {row.get('source_name', UNKNOWN)} — {row.get('source_url', UNKNOWN)}"), body))
        story.append(Spacer(1, 8))

    story.append(Spacer(1, 10))
    story.append(Paragraph(ar(NOTE), body))
    SimpleDocTemplate(str(pdf_path), pagesize=landscape(A4)).build(story)


# ---------- الواجهة ----------
def build_daily_report(store: IncidentStore, day: str | None = None) -> dict:
    """يعمل تقرير اليوم (docx + pdf) ويرجّع مساراته وملخصه."""
    day = day or today_iso()
    docx_path, pdf_path = report_paths(day)
    build_docx(store, day, docx_path)
    pdf_result, warning = build_pdf(store, day, docx_path, pdf_path)
    rows = store.rows_on(day)
    return {
        "status": "ok",
        "day": day,
        "rows": len(rows),
        "docx": str(docx_path),
        "pdf": str(pdf_result) if pdf_result else None,
        "files": [str(p) for p in (docx_path, pdf_result) if p],
        "warning": warning,
        "summary": summarize(rows),
    }
