"""بناء الحصر اليومي النصي اللي بيتبعت على تليجرام.

بيبدأ بالعدادات (النهاردة / التراكمي)، وبعدها أهم الحوادث، وآخر سطور عن
التقرير واللينك. كل الأرقام من السجل، والمعلّق بيتعرض في سطر منفصل.
"""

from __future__ import annotations

from .config_legacy import UNKNOWN, VERIFIED
from .counters import day_counters, format_counters, total_counters
from .incidents import IncidentStore, to_int, today_iso


def _short(text: str, limit: int = 90) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _line(row: dict) -> str:
    where = " - ".join(
        x for x in (row.get("country", UNKNOWN), row.get("place", UNKNOWN))
        if x and x != UNKNOWN
    ) or UNKNOWN
    toll = []
    if to_int(row.get("killed")) is not None:
        toll.append(f"قتلى {row['killed']}")
    if to_int(row.get("injured")) is not None:
        toll.append(f"مصابين {row['injured']}")
    toll_text = " / ".join(toll) if toll else "أرقام غير مسجلة"
    mark = "" if row.get("verification") == VERIFIED else "⚠️ "
    return (
        f"{mark}[{row.get('category', UNKNOWN)}] {where}: "
        f"{_short(row.get('description'))} ({toll_text}) — {row.get('source_name', UNKNOWN)}"
    )


def build_digest(
    store: IncidentStore,
    day: str | None = None,
    top_n: int = 5,
    report: dict | None = None,
    drive: dict | None = None,
) -> str:
    day = day or today_iso()
    rows = store.rows_on(day)
    accepted = [r for r in rows if r.get("verification") == VERIFIED]
    pending = [r for r in rows if r.get("verification") != VERIFIED]

    lines = [f"📊 حصر حوادث الأسلحة — {day}", ""]
    lines += format_counters(day_counters(store, day), total_counters(store))
    lines.append("")

    if not rows:
        lines.append("مفيش حوادث جديدة مسجلة النهاردة.")
    else:
        ranked = sorted(
            accepted,
            key=lambda r: (-(to_int(r.get("killed")) or 0), -(to_int(r.get("injured")) or 0)),
        )
        shown = ranked[:top_n]
        if len(shown) < top_n:
            shown += pending[: top_n - len(shown)]
        if shown:
            lines.append(f"أهم {len(shown)} حوادث:")
            for i, row in enumerate(shown, start=1):
                lines.append(f"{i}) {_line(row)}")

    if report and report.get("docx"):
        lines.append("")
        lines.append(f"📄 تقرير اليوم: reports/{day}.docx و reports/{day}.pdf")
        if report.get("warning"):
            lines.append("   ملاحظة: " + report["warning"])
    if drive and drive.get("status") == "ok":
        lines.append("")
        for name, link in drive.get("links", {}).items():
            lines.append(f"☁️ {name}: {link}")
    return "\n".join(lines)


# ======================================================================
# حصر صفقات الأسلحة — قسم منفصل تمامًا عن حوادث الأسلحة المتفجرة.
# ======================================================================
def _deal_line(row: dict) -> str:
    from .deals import deal_value_label

    buyer = row.get("buyer", UNKNOWN) or UNKNOWN
    seller = row.get("seller", UNKNOWN) or UNKNOWN
    system = _short(row.get("weapon_system", UNKNOWN), 70)
    value = deal_value_label(row)
    flag = " ⛔" if row.get("legality") == "غير مشروعة" else ""
    return (
        f"{buyer} ← {seller}: {system} ({value}) "
        f"[{row.get('status', UNKNOWN)}]{flag} — {row.get('source_name', UNKNOWN)}"
    )


def build_deals_digest(
    store,
    day: str | None = None,
    top_n: int = 5,
    report: dict | None = None,
    illicit_report: dict | None = None,
) -> str:
    """حصر الصفقات اليومي: عدادات + أهم الصفقات + لينك التقارير."""
    day = day or today_iso()
    rows = store.rows_on(day)
    total = store.cumulative()
    today_illegal = [r for r in rows if r.get("legality") == "غير مشروعة"]

    value_usd = sum(
        to_int(r.get("value_amount")) or 0 for r in rows if r.get("currency") == "USD"
    )
    if value_usd >= 1_000_000_000:
        value_label = f"{value_usd / 1_000_000_000:.2f} مليار USD"
    elif value_usd:
        value_label = f"{value_usd / 1_000_000:.1f} مليون USD"
    else:
        value_label = "0"

    diversions = sum(1 for r in rows if r.get("diversion") == "نعم")
    captures = sum(1 for r in rows if r.get("op_type") == "استيلاء")
    seizures = sum(1 for r in rows if r.get("op_type") == "ضبطية")
    try:
        chains = store.chains_on(day)
    except Exception:
        chains = []

    lines = [f"🤝 حصر صفقات الأسلحة — {day}", ""]
    lines.append(
        f"العداد النهاردة: {len(rows)} صفقة | قيمة معلنة: {value_label} | "
        f"غير مشروعة: {len(today_illegal)}"
    )
    violations: dict[str, int] = {}
    for row in rows:
        label = str(row.get("att_violation", "") or "")
        if label.startswith("المادة"):
            violations[label] = violations.get(label, 0) + 1
    lines.append(
        f"تحويلات وجهة: {diversions} | استيلاءات: {captures} | ضبطيات: {seizures} | "
        f"سلاسل مكتملة: {len(chains)}"
    )
    if violations:
        parts = [f"{label.split(' — ')[0]} {count}" for label, count in violations.items()]
        lines.append("مخالفات بمواد المعاهدة: " + " | ".join(parts))
    displays = sum(1 for r in rows if r.get("record_type") == "عرض في معرض")
    if displays:
        lines.append(f"عروض منظومات في معارض: {displays} (منفصلة عن الصفقات).")
    lines.append(
        f"العداد التراكمي من {total['since'] or 'بداية التشغيل'}: "
        f"{total['deals']} صفقة | غير مشروعة: {total['illegal']}"
    )
    lines.append("")

    if not rows:
        lines.append("مفيش صفقات جديدة مسجلة النهاردة.")
    else:
        shown = sorted(rows, key=lambda r: -(to_int(r.get("value_amount")) or 0))[:top_n]
        lines.append(f"أهم {len(shown)} صفقات:")
        for i, row in enumerate(shown, start=1):
            lines.append(f"{i}) {_deal_line(row)}")

    if report and report.get("docx"):
        lines.append("")
        lines.append(f"📄 تقرير الصفقات: reports/{day}_deals.docx و reports/{day}_deals.pdf")
        if report.get("warning"):
            lines.append("   ملاحظة: " + report["warning"])
    if illicit_report and illicit_report.get("docx"):
        lines.append(
            f"⛔ تقرير التجارة غير المشروعة: reports/illicit_{day}.docx "
            f"({illicit_report.get('rows', 0)} حالة إجمالًا)"
        )
    lines.append("")
    lines.append("(سجل الصفقات منفصل عن سجل حوادث الأسلحة المتفجرة.)")
    return "\n".join(lines)
