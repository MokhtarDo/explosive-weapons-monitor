"""تقرير صفقات الأسلحة اليومي (Word + PDF) وتقرير التجارة غير المشروعة.

التقرير اليومي: reports/YYYY-MM-DD_deals.docx و .pdf
تقرير التجارة غير المشروعة: reports/illicit_YYYY-MM-DD.docx و .pdf

سجل الصفقات منفصل تمامًا عن سجل حوادث الأسلحة المتفجرة: التقرير ده مش فيه
ولا حادثة واحدة، وكل صف فيه لينك مصدره.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

from .config_legacy import (
    ASSESS_IRRESPONSIBLE,
    ASSESS_RESPONSIBLE,
    ASSESS_SUSPECTED,
    ASSESS_UNDETERMINED,
    DEAL_STATUSES,
    ILLEGAL,
    LEGAL,
    DIVERSION_YES,
    LEGALITY_UNKNOWN,
    RECORD_DISPLAY,
    REPORTS_DIR,
    UNKNOWN,
    VERIFIED,
)
from .deals import DealStore, chains_from_rows, deal_value_label, to_int, today_iso

# ورقة عرضية A4: المساحة القابلة للاستخدام حوالي 26.7 سم
DEAL_WIDTHS = [1.5, 2.2, 1.9, 3.8, 1.7, 1.7, 1.7, 1.7, 1.7, 2.2, 1.4, 1.6, 3.0]

DEAL_COLUMNS = [
    ("deal_date", "التاريخ"),
    ("seller", "البائع (المصدّر)"),
    ("buyer", "المشتري"),
    ("weapon_system", "السلاح/المنظومة"),
    ("_value", "القيمة"),
    ("status", "الحالة"),
    ("record_type", "نوع السطر"),
    ("doc_type", "نوع الوثيقة"),
    ("op_type", "نوع العملية"),
    ("exhibition", "المعرض"),
    ("chain_id", "السلسلة"),
    ("source_name", "المصدر"),
    ("_link", "اللينك"),
]

CHAIN_WIDTHS = [1.7, 2.4, 2.6, 2.4, 2.6, 2.2, 1.8, 2.0, 3.4]

CHAIN_COLUMNS = [
    ("chain_id", "السلسلة"),
    ("origin", "المنشأ"),
    ("seller", "المصدّر الأول"),
    ("intermediary", "المستلم الوسيط"),
    ("end_user", "المستلم النهائي"),
    ("op_type", "نوع العملية"),
    ("deal_date", "التاريخ"),
    ("source_name", "المصدر"),
    ("_link", "اللينك"),
]

ASSESS_WIDTHS = [1.6, 2.0, 1.4, 2.0, 1.8, 2.3, 3.6, 2.1, 2.1, 1.8, 1.8, 2.2]

ASSESS_COLUMNS = [
    ("deal_date", "التاريخ"),
    ("buyer", "المشتري"),
    ("buyer_type", "نوع المشتري"),
    ("end_user", "الجهة المستلمة النهائية"),
    ("assessment", "التقييم"),
    ("att_violation", "المادة المخالفة"),
    ("_basis", "أساس التقييم (ATT)"),
    ("_diversion", "تحويل وجهة"),
    ("legality", "الوضع القانوني"),
    ("evidence_type", "نوع الدليل"),
    ("assessment_source", "مصدر التقييم"),
    ("_link", "اللينك"),
]

ILLICIT_WIDTHS = [1.8, 2.2, 1.8, 2.2, 4.4, 2.2, 2.0, 2.2, 1.8, 1.9, 3.4]

ILLICIT_COLUMNS = [
    ("deal_date", "التاريخ"),
    ("buyer", "المشتري"),
    ("end_user_type", "الجهة المستلمة"),
    ("seller", "البائع"),
    ("weapon_system", "السلاح/المنظومة"),
    ("legality_reason", "سبب الوصف"),
    ("assessment", "التقييم"),
    ("att_basis", "أساس التقييم"),
    ("evidence_type", "نوع الدليل"),
    ("status", "الحالة"),
    ("_link", "اللينك"),
]

NOTE = (
    "ملاحظة: سجل الصفقات منفصل عن سجل حوادث الأسلحة المتفجرة. القيم كما وردت في "
    "المصدر بعملتها (مفيش تحويل عملات ولا تقديرات)، و«غير مسجل» معناها إن المعلومة "
    "مش مذكورة في المصدر. الوصف القانوني «غير مشروعة» مكتوب بس لما نص المصدر يدعمه. "
    "التقرير آلي ومحتاج مراجعة بشرية قبل أي نشر."
)


# ---------- ملخصات ----------
def summarize_deals(rows: list[dict]) -> dict:
    by_status = []
    for status in DEAL_STATUSES:
        group = [r for r in rows if r.get("status") == status]
        if group:
            by_status.append({"status": status, "count": len(group)})
    legality = {
        LEGAL: sum(1 for r in rows if r.get("legality") == LEGAL),
        ILLEGAL: sum(1 for r in rows if r.get("legality") == ILLEGAL),
        LEGALITY_UNKNOWN: sum(1 for r in rows if r.get("legality") not in (LEGAL, ILLEGAL)),
    }
    value_usd = sum(
        to_int(r.get("value_amount")) or 0 for r in rows if r.get("currency") == "USD"
    )
    value_eur = sum(
        to_int(r.get("value_amount")) or 0 for r in rows if r.get("currency") == "EUR"
    )
    buyers = sorted({r.get("buyer", UNKNOWN) for r in rows if r.get("buyer") not in ("", UNKNOWN)})
    sellers = sorted({r.get("seller", UNKNOWN) for r in rows if r.get("seller") not in ("", UNKNOWN)})
    assessments = {
        ASSESS_RESPONSIBLE: sum(1 for r in rows if r.get("assessment") == ASSESS_RESPONSIBLE),
        ASSESS_IRRESPONSIBLE: sum(1 for r in rows if r.get("assessment") == ASSESS_IRRESPONSIBLE),
        ASSESS_SUSPECTED: sum(1 for r in rows if r.get("assessment") == ASSESS_SUSPECTED),
        ASSESS_UNDETERMINED: sum(1 for r in rows if r.get("assessment") not in (
            ASSESS_RESPONSIBLE, ASSESS_IRRESPONSIBLE, ASSESS_SUSPECTED)),
    }
    return {
        "total": len(rows),
        "by_status": by_status,
        "legality": legality,
        "assessments": assessments,
        "diversions": sum(1 for r in rows if r.get("diversion") == DIVERSION_YES),
        "exhibitions": sum(1 for r in rows if r.get("exhibition") not in ("", UNKNOWN, None)),
        "displays": sum(1 for r in rows if r.get("record_type") == RECORD_DISPLAY),
        "violations": sum(
            1 for r in rows if str(r.get("att_violation", "")).startswith("المادة")
        ),
        "by_violation": _violation_counts(rows),
        "value_usd": value_usd,
        "value_eur": value_eur,
        "rows_without_value": sum(1 for r in rows if to_int(r.get("value_amount")) is None),
        "rows_without_link": sum(
            1 for r in rows if not str(r.get("source_url", "")).strip() or r.get("source_url") == UNKNOWN
        ),
        "verified": sum(1 for r in rows if r.get("verification") == VERIFIED),
        "buyers": buyers,
        "sellers": sellers,
    }


def _violation_counts(rows: list[dict]) -> list[dict]:
    counts: dict[str, int] = {}
    for row in rows:
        label = str(row.get("att_violation", UNKNOWN) or UNKNOWN)
        if label.startswith("المادة"):
            counts[label] = counts.get(label, 0) + 1
    return [
        {"label": label, "count": count}
        for label, count in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    ]


def summarize_illicit(rows: list[dict]) -> dict:
    def bucket(key: str) -> list[dict]:
        counts: dict[str, int] = {}
        for row in rows:
            label = row.get(key) or UNKNOWN
            counts[label] = counts.get(label, 0) + 1
        return [
            {"label": label, "count": count}
            for label, count in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
        ]

    dates = sorted(r.get("deal_date", "") for r in rows if r.get("deal_date") not in ("", UNKNOWN))
    return {
        "total": len(rows),
        "by_buyer": bucket("buyer"),
        "by_buyer_type": bucket("buyer_type"),
        "by_seller": bucket("seller"),
        "by_weapon": bucket("weapon_system"),
        "by_evidence": bucket("evidence_type"),
        "by_reason": bucket("legality_reason"),
        "by_status": bucket("status"),
        "by_assessment": bucket("assessment"),
        "by_att_basis": bucket("att_basis"),
        "by_end_user_type": bucket("end_user_type"),
        "diversions": [r for r in rows if r.get("diversion") == DIVERSION_YES],
        "first_date": dates[0] if dates else None,
        "last_date": dates[-1] if dates else None,
    }


# ---------- أدوات Word ----------
def _add_hyperlink(paragraph, url: str, text: str | None = None, size_pt: float = 7) -> None:
    """يحط لينك حقيقي قابل للضغط جوه خلية جدول."""
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    part = paragraph.part
    r_id = part.relate_to(url, RT.HYPERLINK, is_external=True)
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


def _short_url(url: str, limit: int = 40) -> str:
    url = str(url or "").strip()
    if len(url) <= limit:
        return url
    return url[: limit - 1] + "…"


def _link_label(url: str) -> str:
    """نص اللينك كما هو (كامل، من غير نقط ولا اختصار) — واللينك نفسه قابل للضغط."""
    raw = str(url or "").strip()
    return raw or UNKNOWN


def _chain_path(chain: dict) -> str:
    """مسار السلسلة: المنشأ → المستلم النهائي لكل حلقة (بدون تكرار)."""
    parts = [str(chain.get("origin", UNKNOWN))]
    for seg in chain.get("segments", []):
        stop = seg.get("end_user")
        if stop in (None, "", UNKNOWN):
            stop = seg.get("buyer")
        parts.append(str(stop))
    deduped: list[str] = []
    for part in parts:
        if not deduped or deduped[-1] != part:
            deduped.append(part)
    return " → ".join(deduped)


def _clip(text, limit: int) -> str:
    """تقصير النص الطويل في التقرير (النص الكامل بيفضل في السجل)."""
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _set_widths(table, widths_cm: list[float]) -> None:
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
    from docx.oxml import OxmlElement

    table._tbl.tblPr.append(OxmlElement("w:bidiVisual"))


def _landscape_section(doc):
    from docx.enum.section import WD_ORIENT
    from docx.shared import Cm

    section = doc.sections[0]
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width, section.page_height = section.page_height, section.page_width
    section.left_margin = section.right_margin = Cm(1.2)
    section.top_margin = section.bottom_margin = Cm(1.2)


def _fill_rows(doc, rows: list[dict], columns: list[tuple[str, str]], widths: list[float]) -> None:
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    table = doc.add_table(rows=1, cols=len(columns))
    table.style = "Table Grid"
    table.autofit = False
    for i, (_, label) in enumerate(columns):
        table.rows[0].cells[i].text = label
    for row in rows:
        cells = table.add_row().cells
        for i, (key, _) in enumerate(columns):
            if key == "_value":
                cells[i].text = deal_value_label(row)
            elif key == "_link":
                url = str(row.get("source_url", "")).strip()
                if url and url != UNKNOWN:
                    _add_hyperlink(cells[i].paragraphs[0], url, _link_label(url))
                else:
                    cells[i].text = UNKNOWN
            elif key == "weapon_system":
                cells[i].text = _clip(row.get(key, UNKNOWN), 130)
            elif key == "_basis":
                basis = str(row.get("att_basis", UNKNOWN) or UNKNOWN)
                reason = str(row.get("assessment_reason", UNKNOWN) or UNKNOWN)
                cells[i].text = _clip(
                    basis if reason in ("", UNKNOWN) else f"{basis} — {reason}", 150
                )
            elif key == "_diversion":
                value = str(row.get("diversion", UNKNOWN) or UNKNOWN)
                detail = str(row.get("diversion_detail", UNKNOWN) or UNKNOWN)
                cells[i].text = _clip(
                    f"{value} — {detail}" if (value == DIVERSION_YES and detail not in ("", UNKNOWN)) else value, 90
                )
            else:
                cells[i].text = str(row.get(key, UNKNOWN) or UNKNOWN)
    _set_widths(table, widths)
    _shrink_font(table, 7)
    _make_rtl(table)
    for cell in table.rows[0].cells:
        for paragraph in cell.paragraphs:
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER


# ---------- تقرير اليوم ----------
def deals_report_paths(day: str) -> tuple[Path, Path]:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    return REPORTS_DIR / f"{day}_deals.docx", REPORTS_DIR / f"{day}_deals.pdf"


def build_deals_docx(store: DealStore, day: str, path: Path) -> Path:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    rows = store.rows_on(day)
    summary = summarize_deals(rows)

    doc = Document()
    _landscape_section(doc)
    doc.add_heading(f"تقرير صفقات الأسلحة — {day}", level=1).alignment = WD_ALIGN_PARAGRAPH.RIGHT
    meta = doc.add_paragraph(
        f"تاريخ الإنشاء: {today_iso()} — عدد الصفقات: {summary['total']} "
        f"(لينك مفتوح: {summary['verified']} / محتاج مراجعة: {summary['total'] - summary['verified']})"
    )
    meta.alignment = WD_ALIGN_PARAGRAPH.RIGHT

    doc.add_heading("الملخص", level=2).alignment = WD_ALIGN_PARAGRAPH.RIGHT
    table = doc.add_table(rows=1, cols=2)
    table.style = "Table Grid"
    table.rows[0].cells[0].text = "البند"
    table.rows[0].cells[1].text = "القيمة"
    for label, value in (
        ("عدد الصفقات", str(summary["total"])),
        ("إجمالي القيمة (USD)", _money(summary["value_usd"])),
        ("إجمالي القيمة (EUR)", _money(summary["value_eur"])),
        ("صفقات من غير قيمة معلنة", str(summary["rows_without_value"])),
        ("مشروعة (معلنة/مرخصة)", str(summary["legality"][LEGAL])),
        ("غير مشروعة", str(summary["legality"][ILLEGAL])),
        ("الوضع القانوني غير مسجل", str(summary["legality"][LEGALITY_UNKNOWN])),
        ("التقييم: مسؤولة", str(summary["assessments"][ASSESS_RESPONSIBLE])),
        ("التقييم: غير مسؤولة", str(summary["assessments"][ASSESS_IRRESPONSIBLE])),
        ("التقييم: مشتبه فيها", str(summary["assessments"][ASSESS_SUSPECTED])),
        ("التقييم: غير محدد", str(summary["assessments"][ASSESS_UNDETERMINED])),
        ("حالات تحويل وجهة", str(summary["diversions"])),
        ("صفقات معلنة في معارض", str(summary["exhibitions"])),
        ("مخالفات مسجلة بمواد المعاهدة", str(summary["violations"])),
        ("عروض في معارض (منظومات)", str(summary["displays"])),
        ("الدول المشترية", "، ".join(summary["buyers"]) or UNKNOWN),
        ("البائعون", "، ".join(summary["sellers"]) or UNKNOWN),
    ):
        cells = table.add_row().cells
        cells[0].text, cells[1].text = label, value
    _set_widths(table, [10.0, 16.0])
    _make_rtl(table)

    if summary["by_status"]:
        doc.add_heading("حسب الحالة", level=2).alignment = WD_ALIGN_PARAGRAPH.RIGHT
        status_table = doc.add_table(rows=1, cols=2)
        status_table.style = "Table Grid"
        status_table.rows[0].cells[0].text = "الحالة"
        status_table.rows[0].cells[1].text = "العدد"
        for item in summary["by_status"]:
            cells = status_table.add_row().cells
            cells[0].text, cells[1].text = item["status"], str(item["count"])
        _set_widths(status_table, [10.0, 4.0])
        _make_rtl(status_table)

    doc.add_heading("الصفقات", level=2).alignment = WD_ALIGN_PARAGRAPH.RIGHT
    if not rows:
        doc.add_paragraph("مفيش صفقات مسجلة في اليوم ده.")
    else:
        _fill_rows(doc, rows, DEAL_COLUMNS, DEAL_WIDTHS)

    chains = store.chains_on(day)
    if chains:
        doc.add_heading("سلاسل النقل (أكتر من حلقة)", level=2).alignment = WD_ALIGN_PARAGRAPH.RIGHT
        doc.add_paragraph(
            f"{len(chains)} سلسلة مسجلة في اليوم ده. كل حلقة ليها مصدرها ولينكها، "
            "والحلقات متربطة برقم سلسلة واحد (chain id)."
        ).alignment = WD_ALIGN_PARAGRAPH.RIGHT
        for chain in chains:
            path_line = _chain_path(chain)
            doc.add_paragraph(
                f"{chain['chain_id']}: {path_line} ({chain['length']} حلقات)"
            ).alignment = WD_ALIGN_PARAGRAPH.RIGHT
            _fill_rows(doc, chain["segments"], CHAIN_COLUMNS, CHAIN_WIDTHS)

    doc.add_heading("التقييم القانوني وفق معاهدة تجارة الأسلحة (ATT)", level=2).alignment = WD_ALIGN_PARAGRAPH.RIGHT
    doc.add_paragraph(
        "أساس التقييم من مواد المعاهدة: المادة 6 (حظر النقل)، المادة 7 (تقييم مخاطر "
        "التصدير)، المادة 11 (منع تحويل الوجهة). «مصدر التقييم» بيقول التقييم جاي "
        "من نص المصدر نفسه ولا استنتاج من فريق الرصد."
    ).alignment = WD_ALIGN_PARAGRAPH.RIGHT
    if rows:
        _fill_rows(doc, rows, ASSESS_COLUMNS, ASSESS_WIDTHS)

    doc.add_paragraph("")
    doc.add_paragraph(NOTE).alignment = WD_ALIGN_PARAGRAPH.RIGHT
    doc.save(str(path))
    return path


def _money(amount: int) -> str:
    if not amount:
        return "0"
    if amount >= 1_000_000_000:
        return f"{amount / 1_000_000_000:.2f}".rstrip("0").rstrip(".") + " مليار"
    if amount >= 1_000_000:
        return f"{amount / 1_000_000:.2f}".rstrip("0").rstrip(".") + " مليون"
    return f"{amount:,}"


# ---------- تقرير التجارة غير المشروعة ----------
def illicit_report_paths(day: str) -> tuple[Path, Path]:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    return REPORTS_DIR / f"illicit_{day}.docx", REPORTS_DIR / f"illicit_{day}.pdf"


def build_illicit_docx(store: DealStore, day: str, path: Path,
                       from_date: str | None = None, to_date: str | None = None) -> Path:
    """تقرير قابل للعدّ للتجارة غير المشروعة: أعداد، دول، أطراف، أنواع سلاح، دليل."""
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    rows = store.illicit(from_date=from_date, to_date=to_date)
    summary = summarize_illicit(rows)
    span = f"{summary['first_date'] or '—'} إلى {summary['last_date'] or '—'}"

    doc = Document()
    _landscape_section(doc)
    doc.add_heading(f"تقرير تجارة الأسلحة غير المشروعة — {day}", level=1).alignment = WD_ALIGN_PARAGRAPH.RIGHT
    meta = doc.add_paragraph(
        f"عدد الحالات: {summary['total']} — المدى الزمني للحالات: {span}\n"
        f"الحالات دي كلها موثقة بمصادرها، وكل صف فيه لينكه. الأرقام محسوبة من السجل، "
        f"مش منقولة من أي منظمة."
    )
    meta.alignment = WD_ALIGN_PARAGRAPH.RIGHT

    def block(title: str, items: list[dict], label: str) -> None:
        if not items:
            return
        doc.add_heading(title, level=2).alignment = WD_ALIGN_PARAGRAPH.RIGHT
        table = doc.add_table(rows=1, cols=2)
        table.style = "Table Grid"
        table.rows[0].cells[0].text = label
        table.rows[0].cells[1].text = "عدد الحالات"
        for item in items:
            cells = table.add_row().cells
            cells[0].text, cells[1].text = str(item["label"]), str(item["count"])
        _set_widths(table, [16.0, 4.0])
        _make_rtl(table)

    block("المخالفات بحسب مادة المعاهدة", _violation_counts(rows), "المادة")
    block("حسب التقييم القانوني (ATT)", summary["by_assessment"], "التقييم")
    block("حسب أساس التقييم (مواد المعاهدة)", summary["by_att_basis"], "الأساس")
    block("حسب الجهة المستلمة النهائية", summary["by_end_user_type"], "الجهة")
    block("حسب المشتري/الطرف", summary["by_buyer"], "المشتري")
    block("حسب نوع الطرف", summary["by_buyer_type"], "نوع الطرف")
    block("حسب البائع", summary["by_seller"], "البائع")
    block("حسب نوع السلاح", summary["by_weapon"], "السلاح")
    block("حسب نوع الدليل", summary["by_evidence"], "نوع الدليل")
    block("حسب سبب الوصف القانوني", summary["by_reason"], "السبب")
    block("حسب الحالة", summary["by_status"], "الحالة")

    chains = chains_from_rows(rows)
    if chains:
        doc.add_heading("سلاسل النقل غير المشروعة (أكتر من حلقة)", level=2).alignment = WD_ALIGN_PARAGRAPH.RIGHT
        for chain in chains:
            path_line = _chain_path(chain)
            doc.add_paragraph(
                f"{chain['chain_id']}: {path_line} ({chain['length']} حلقات)"
            ).alignment = WD_ALIGN_PARAGRAPH.RIGHT
            _fill_rows(doc, chain["segments"], CHAIN_COLUMNS, CHAIN_WIDTHS)

    if summary["diversions"]:
        doc.add_heading("حالات تحويل الوجهة (diversion)", level=2).alignment = WD_ALIGN_PARAGRAPH.RIGHT
        doc.add_paragraph(
            f"{len(summary['diversions'])} حالة اتسجل فيها تحويل وجهة — كل واحدة "
            "مصدرها ولينكها في الجدول اللي تحت."
        ).alignment = WD_ALIGN_PARAGRAPH.RIGHT
        _fill_rows(doc, summary["diversions"], ILLICIT_COLUMNS, ILLICIT_WIDTHS)

    doc.add_heading("الحالات", level=2).alignment = WD_ALIGN_PARAGRAPH.RIGHT
    if not rows:
        doc.add_paragraph("مفيش حالات تجارة غير مشروعة مسجلة في المدى ده.")
    else:
        _fill_rows(doc, rows, ILLICIT_COLUMNS, ILLICIT_WIDTHS)

    doc.add_paragraph("")
    doc.add_paragraph(
        "ملاحظة: الحالة بتتسجل «غير مشروعة» بس لما المصدر نفسه يوصفها كده "
        "(تهريب، ضبط، خرق حظر تسليح أو عقوبات، تحويل مسار، بيع لجماعة مسلحة أو "
        "تنظيم إرهابي). أي حالة مش واضحة بتتسجل «غير مسجل» ومش بتدخل في العدّاد. "
        "التقرير آلي ومحتاج مراجعة بشرية قبل النشر."
    ).alignment = WD_ALIGN_PARAGRAPH.RIGHT
    doc.save(str(path))
    return path


# ---------- PDF ----------
def _soffice() -> str | None:
    for name in ("soffice", "libreoffice"):
        found = shutil.which(name)
        if found:
            return found
    return None


def docx_to_pdf(docx_path: Path, pdf_path: Path) -> tuple[Path | None, str | None]:
    """تحويل Word لـPDF بـLibreOffice (بيدي أفضل عربي)."""
    binary = _soffice()
    if not binary:
        return None, "LibreOffice مش متسطّب، الـPDF مش هيتعمل. التقرير الـWord جاهز."
    try:
        subprocess.run(
            [binary, "--headless", "--convert-to", "pdf", "--outdir",
             str(pdf_path.parent), str(docx_path)],
            check=True, capture_output=True, timeout=240,
        )
    except (subprocess.SubprocessError, OSError) as exc:
        return None, f"تحويل الـPDF فشل: {type(exc).__name__}"
    return (pdf_path, None) if pdf_path.exists() else (None, "الـPDF مش اتعمل.")


# ---------- الواجهة ----------
def build_daily_deals_report(store: DealStore, day: str | None = None) -> dict:
    """يعمل تقرير صفقات اليوم (docx + pdf) ويرجّع مساراته وملخصه."""
    day = day or today_iso()
    docx_path, pdf_path = deals_report_paths(day)
    build_deals_docx(store, day, docx_path)
    pdf_result, warning = docx_to_pdf(docx_path, pdf_path)
    rows = store.rows_on(day)
    return {
        "status": "ok",
        "day": day,
        "rows": len(rows),
        "docx": str(docx_path),
        "pdf": str(pdf_result) if pdf_result else None,
        "files": [str(p) for p in (docx_path, pdf_result) if p],
        "warning": warning,
        "summary": summarize_deals(rows),
    }


def build_illicit_report(store: DealStore, day: str | None = None,
                         from_date: str | None = None, to_date: str | None = None) -> dict:
    """تقرير تجارة الأسلحة غير المشروعة (docx + pdf)."""
    day = day or today_iso()
    docx_path, pdf_path = illicit_report_paths(day)
    build_illicit_docx(store, day, docx_path, from_date=from_date, to_date=to_date)
    pdf_result, warning = docx_to_pdf(docx_path, pdf_path)
    rows = store.illicit(from_date=from_date, to_date=to_date)
    return {
        "status": "ok",
        "day": day,
        "rows": len(rows),
        "docx": str(docx_path),
        "pdf": str(pdf_result) if pdf_result else None,
        "files": [str(p) for p in (docx_path, pdf_result) if p],
        "warning": warning,
        "summary": summarize_illicit(rows),
    }
