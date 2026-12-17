"""أدوات مساعدة لتقرير Word عربي من اليمين للشمال."""
from __future__ import annotations

from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor


def set_section_rtl(section) -> None:
    """اتجاه الصفحة من اليمين للشمال."""
    sect_pr = section._sectPr
    bidi = OxmlElement("w:bidi")
    sect_pr.append(bidi)


def rtl_paragraph(paragraph, size: int | None = None, bold: bool = False,
                  align=WD_ALIGN_PARAGRAPH.RIGHT, font: str = "Arial") -> None:
    """يخلي الفقرة RTL بمحاذاة يمين وخط عربي."""
    p_pr = paragraph._p.get_or_add_pPr()
    bidi = OxmlElement("w:bidi")
    p_pr.append(bidi)
    paragraph.alignment = align
    for run in paragraph.runs:
        r_pr = run._element.get_or_add_rPr()
        rtl = OxmlElement("w:rtl")
        r_pr.append(rtl)
        run.font.name = font
        run.font.size = Pt(size) if size else run.font.size
        run.bold = bold or run.bold
        rfonts = r_pr.find(qn("w:rFonts"))
        if rfonts is None:
            rfonts = OxmlElement("w:rFonts")
            r_pr.append(rfonts)
        rfonts.set(qn("w:cs"), font)
        rfonts.set(qn("w:ascii"), font)
        rfonts.set(qn("w:hAnsi"), font)


def add_paragraph(doc, text: str, size: int = 14, bold: bool = False, font: str = "Arial",
                  align=WD_ALIGN_PARAGRAPH.RIGHT, color: RGBColor | None = None):
    p = doc.add_paragraph()
    run = p.add_run(text)
    if color:
        run.font.color.rgb = color
    rtl_paragraph(p, size=size, bold=bold, align=align, font=font)
    return p


def table_rtl(table) -> None:
    """الجدول يتقرأ من اليمين للشمال."""
    tbl_pr = table._tbl.tblPr
    bidi = OxmlElement("w:bidiVisual")
    tbl_pr.append(bidi)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER


def shade_cell(cell, hex_color: str = "D9E2F3") -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_color)
    tc_pr.append(shd)


def add_hyperlink(paragraph, url: str, text: str, size: int = 10, font: str = "Arial") -> None:
    """لينك قابل للضغط جوه خلية/فقرة."""
    part = paragraph.part
    r_id = part.relate_to(
        url,
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
        is_external=True,
    )
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), r_id)
    new_run = OxmlElement("w:r")
    r_pr = OxmlElement("w:rPr")
    rfonts = OxmlElement("w:rFonts")
    rfonts.set(qn("w:cs"), font)
    rfonts.set(qn("w:ascii"), font)
    rfonts.set(qn("w:hAnsi"), font)
    r_pr.append(rfonts)
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "0563C1")
    r_pr.append(color)
    underline = OxmlElement("w:u")
    underline.set(qn("w:val"), "single")
    r_pr.append(underline)
    sz = OxmlElement("w:sz")
    sz.set(qn("w:val"), str(size * 2))
    r_pr.append(sz)
    rtl = OxmlElement("w:rtl")
    r_pr.append(rtl)
    new_run.append(r_pr)
    text_el = OxmlElement("w:t")
    text_el.text = text
    new_run.append(text_el)
    hyperlink.append(new_run)
    paragraph._p.append(hyperlink)
