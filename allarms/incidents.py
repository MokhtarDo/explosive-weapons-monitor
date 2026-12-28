"""السجل: قراءة وكتابة incidents.csv، والبحث والإحصاء والتصدير.

كل الحسابات (المجاميع، الإحصاءات، التصدير) بتتعمل هنا بكود عادي،
مش بالموديل، عشان الأرقام تبقى مضمونة ومفيش تخمين.
"""

from __future__ import annotations

import csv
import re
from datetime import date, datetime
from pathlib import Path

from .config_legacy import (
    CASE_TYPES,
    CATEGORIES,
    CSV_COLUMNS,
    DAILY_DIR,
    INCIDENTS_CSV,
    INCIDENTS_XLSX,
    NEEDS_REVIEW,
    REPORTS_DIR,
    UNKNOWN,
    VERIFIED,
)

AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
TASHKEEL = re.compile(r"[\u064B-\u0652\u0670\u0640]")


def normalize_ar(text: str) -> str:
    """توحيد بسيط للنص العربي عشان البحث يلاقي (أ/إ/آ → ا، ة → ه، ى → ي)."""
    text = str(text or "").translate(AR_DIGITS)
    text = TASHKEEL.sub("", text)
    text = text.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
    text = text.replace("ة", "ه").replace("ى", "ي")
    return re.sub(r"\s+", " ", text).strip().lower()


def to_int(value) -> int | None:
    """يحوّل رقم مكتوب لنص إلى int. يرجّع None لو مش رقم واضح.

    مش بنحاول نفهم المدى (زي "12-15") عشان ما نغلطش، بنسيبه None.
    """
    raw = str(value if value is not None else "").translate(AR_DIGITS)
    raw = raw.replace(",", "").replace("٫", "").strip()
    if not raw or raw == UNKNOWN:
        return None
    if re.fullmatch(r"\d+", raw):
        return int(raw)
    return None


def parse_date(value) -> str | None:
    """يرجّع التاريخ بصيغة YYYY-MM-DD، أو None لو الصيغة مش واضحة."""
    raw = str(value or "").strip().translate(AR_DIGITS)
    if not raw or raw == UNKNOWN:
        return None
    m = re.fullmatch(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", raw)
    if m:
        y, mo, d = (int(x) for x in m.groups())
        try:
            return date(y, mo, d).isoformat()
        except ValueError:
            return None
    return None


def month_of(value) -> str:
    """شهر الحادثة بصيغة YYYY-MM، أو 'غير مسجل'."""
    iso = parse_date(value)
    return iso[:7] if iso else UNKNOWN


def today_iso() -> str:
    return date.today().isoformat()


class IncidentStore:
    """السجل كله في ملف CSV واحد. صف واحد لكل حادثة."""

    def __init__(self, csv_path: Path | str | None = None) -> None:
        self.csv_path = Path(csv_path or INCIDENTS_CSV)
        self._ensure_file()

    # ---------- قراءة وكتابة ----------
    def _ensure_file(self) -> None:
        if not self.csv_path.exists():
            self.csv_path.parent.mkdir(parents=True, exist_ok=True)
            with self.csv_path.open("w", newline="", encoding="utf-8-sig") as f:
                csv.DictWriter(f, fieldnames=CSV_COLUMNS).writeheader()

    def rows(self) -> list[dict]:
        with self.csv_path.open(newline="", encoding="utf-8-sig") as f:
            return [{k: (v or "") for k, v in r.items()} for r in csv.DictReader(f)]

    def _append(self, row: dict) -> None:
        with self.csv_path.open("a", newline="", encoding="utf-8-sig") as f:
            csv.DictWriter(f, fieldnames=CSV_COLUMNS).writerow(row)

    def next_id(self) -> str:
        numbers = [
            int(m.group(1))
            for r in self.rows()
            if (m := re.fullmatch(r"INC-(\d+)", r.get("id", "")))
        ]
        return f"INC-{max(numbers, default=0) + 1:04d}"

    # ---------- تجهيز الصف ----------
    def build_row(self, record: dict) -> dict:
        """يحوّل البيانات الجاية من الموديل لصف كامل، ويملأ الناقص بـ«غير مسجل»."""
        row = {col: UNKNOWN for col in CSV_COLUMNS}
        for key in CSV_COLUMNS:
            value = record.get(key)
            if value not in (None, "", []):
                row[key] = " ".join(str(value).split())

        row["id"] = record.get("id") or self.next_id()
        row["incident_date"] = parse_date(record.get("incident_date")) or UNKNOWN
        row["date_collected"] = parse_date(record.get("date_collected")) or today_iso()
        row["killed"] = self._num_cell(record.get("killed"))
        row["injured"] = self._num_cell(record.get("injured"))
        row["civilian_killed"] = self._num_cell(record.get("civilian_killed"))
        row["civilian_injured"] = self._num_cell(record.get("civilian_injured"))
        if row["case_type"] not in CASE_TYPES:
            row["case_type"] = UNKNOWN
        if row["category"] not in CATEGORIES:
            row["category"] = UNKNOWN
        if row["verification"] not in (VERIFIED, NEEDS_REVIEW):
            row["verification"] = NEEDS_REVIEW
        return row

    @staticmethod
    def _num_cell(value) -> str:
        number = to_int(value)
        return str(number) if number is not None else UNKNOWN

    # ---------- منع التكرار ----------
    @staticmethod
    def duplicate_key(row: dict) -> tuple:
        """مفتاح التكرار: نفس اليوم + نفس الدولة/المكان + نفس الفئة."""
        iso = parse_date(row.get("incident_date"))
        country = normalize_ar(row.get("country", ""))
        place = normalize_ar(row.get("place", ""))
        category = row.get("category", "")
        if iso and country and country != normalize_ar(UNKNOWN):
            return ("key", iso, country, place, category)
        return ("url", str(row.get("source_url", "")).strip().lower())

    def find_duplicate(self, row: dict) -> dict | None:
        key = self.duplicate_key(row)
        url = str(row.get("source_url", "")).strip().lower()
        for existing in self.rows():
            if url and url != UNKNOWN.lower() and url == existing.get("source_url", "").strip().lower():
                return existing
            if self.duplicate_key(existing) == key:
                return existing
        return None

    def add(self, record: dict) -> dict:
        """يضيف صف جديد، ولو الحادثة موجودة بيرجّع الصف القديم بدل ما يكرر."""
        row = self.build_row(record)
        duplicate = self.find_duplicate(row)
        if duplicate:
            return {
                "status": "duplicate",
                "existing_id": duplicate.get("id", ""),
                "message": f"الحادثة دي موجودة بالفعل برقم {duplicate.get('id', '')} — مش هتتكرر.",
            }
        self._append(row)
        return {"status": "saved", "id": row["id"], "row": row}

    # ---------- بحث ----------
    def _filtered(
        self,
        category: str | None = None,
        country: str | None = None,
        case_type: str | None = None,
        verification: str | None = None,
        from_date: str | None = None,
        to_date: str | None = None,
        keyword: str | None = None,
    ) -> list[dict]:
        start, end = parse_date(from_date), parse_date(to_date)
        needle = normalize_ar(keyword) if keyword else ""
        country_n = normalize_ar(country) if country and country != UNKNOWN else ""
        out = []
        for row in self.rows():
            if category and row.get("category") != category:
                continue
            if case_type and row.get("case_type") != case_type:
                continue
            if verification and row.get("verification") != verification:
                continue
            if country_n and country_n not in normalize_ar(row.get("country", "")):
                continue
            day = parse_date(row.get("incident_date")) or parse_date(row.get("date_collected"))
            if start and (not day or day < start):
                continue
            if end and (not day or day > end):
                continue
            if needle:
                haystack = normalize_ar(
                    " ".join(
                        row.get(k, "")
                        for k in (
                            "description", "country", "place", "weapon_type",
                            "party", "target", "notes", "source_name",
                        )
                    )
                )
                if needle not in haystack:
                    continue
            out.append(row)
        out.sort(key=lambda r: (r.get("incident_date", ""), r.get("id", "")), reverse=True)
        return out

    def search(self, limit: int = 20, **filters) -> list[dict]:
        rows = self._filtered(**filters)
        return rows[: max(1, min(int(limit or 20), 100))]

    # ---------- إحصاء ----------
    def stats(self, group_by: str = "category", from_date=None, to_date=None) -> dict:
        rows = self._filtered(from_date=from_date, to_date=to_date)
        totals = {
            "incidents": len(rows),
            "killed": 0,
            "injured": 0,
            "civilian_killed": 0,
            "civilian_injured": 0,
            "rows_without_killed": 0,
            "rows_without_injured": 0,
        }
        groups: dict[str, dict] = {}
        for row in rows:
            killed = to_int(row.get("killed"))
            injured = to_int(row.get("injured"))
            civ_k = to_int(row.get("civilian_killed")) or 0
            civ_i = to_int(row.get("civilian_injured")) or 0
            if killed is None:
                totals["rows_without_killed"] += 1
            if injured is None:
                totals["rows_without_injured"] += 1
            totals["killed"] += killed or 0
            totals["injured"] += injured or 0
            totals["civilian_killed"] += civ_k
            totals["civilian_injured"] += civ_i

            if group_by == "month":
                label = month_of(row.get("incident_date"))
            elif group_by == "country":
                label = row.get("country") or UNKNOWN
            elif group_by == "case_type":
                label = row.get("case_type") or UNKNOWN
            elif group_by == "verification":
                label = row.get("verification") or UNKNOWN
            elif group_by == "none":
                label = "الإجمالي"
            else:
                label = row.get("category") or UNKNOWN
            bucket = groups.setdefault(
                label,
                {"label": label, "incidents": 0, "killed": 0, "injured": 0,
                 "civilian_killed": 0, "civilian_injured": 0},
            )
            bucket["incidents"] += 1
            bucket["killed"] += killed or 0
            bucket["injured"] += injured or 0
            bucket["civilian_killed"] += civ_k
            bucket["civilian_injured"] += civ_i

        ordered = sorted(groups.values(), key=lambda g: (-g["incidents"], -g["killed"]))
        return {"totals": totals, "groups": ordered, "group_by": group_by}

    def cumulative(self, verified_only: bool = False) -> dict:
        """العدّاد التراكمي من أول يوم في السجل."""
        rows = self.rows()
        if verified_only:
            rows = [r for r in rows if r.get("verification") == VERIFIED]
        dates = sorted(
            d for r in rows
            if (d := (parse_date(r.get("incident_date")) or parse_date(r.get("date_collected"))))
        )
        return {
            "since": dates[0] if dates else None,
            "incidents": len(rows),
            "killed": sum(to_int(r.get("killed")) or 0 for r in rows),
            "injured": sum(to_int(r.get("injured")) or 0 for r in rows),
        }

    def rows_on(self, day: str | None = None) -> list[dict]:
        """الحوادث اللي اتجمعت في يوم معين (الافتراضي: النهاردة)."""
        target = parse_date(day) or today_iso()
        return [r for r in self.rows() if r.get("date_collected") == target]

    # ---------- تحديث حالة التحقق ----------
    def apply_verification(self, mapping: dict[str, str]) -> int:
        """يحدّث عمود verification لصفوف بعينها (بعد المراجعة)."""
        if not mapping:
            return 0
        rows = self.rows()
        changed = 0
        for row in rows:
            new_value = mapping.get(row.get("id", ""))
            if new_value and row.get("verification") != new_value:
                row["verification"] = new_value
                changed += 1
        with self.csv_path.open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
        return changed

    # ---------- تصدير ----------
    def export(self, fmt: str = "csv", from_date=None, to_date=None, title=None) -> dict:
        rows = self._filtered(from_date=from_date, to_date=to_date)
        if not rows:
            return {"error": "مفيش صفوف في المدى الزمني ده، مفيش حاجة تتصدّر."}
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M")
        fmt = (fmt or "csv").lower()
        if fmt == "csv":
            path = REPORTS_DIR / f"incidents_{stamp}.csv"
            with path.open("w", newline="", encoding="utf-8-sig") as f:
                writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
                writer.writeheader()
                writer.writerows(rows)
            return {"status": "ok", "format": "csv", "rows": len(rows), "file": str(path)}

        if fmt in ("docx", "word"):
            path = REPORTS_DIR / f"incidents_{stamp}.docx"
            self._write_docx(path, rows, title or "سجل حوادث الأسلحة")
            return {"status": "ok", "format": "docx", "rows": len(rows), "file": str(path)}

        return {"error": f"صيغة غير معروفة: {fmt}. استخدم csv أو docx."}

    def export_day_csv(self, day: str | None = None) -> dict:
        """ملف CSV منفصل لحوادث يوم واحد: data/daily/YYYY-MM-DD.csv"""
        day = parse_date(day) or today_iso()
        rows = self.rows_on(day)
        DAILY_DIR.mkdir(parents=True, exist_ok=True)
        path = DAILY_DIR / f"{day}.csv"
        with path.open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
        return {"status": "ok", "day": day, "rows": len(rows), "file": str(path)}

    def export_xlsx(self, path: Path | str | None = None) -> dict:
        """مصنف Excel واحد: شيت لكل يوم + شيت السجل الكامل + شيت الإحصاءات."""
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font
        except ImportError:
            return {"error": "مكتبة openpyxl مش متسطّبة. شغّل: pip install -r requirements.txt"}

        rows = self.rows()
        target = Path(path or INCIDENTS_XLSX)
        target.parent.mkdir(parents=True, exist_ok=True)

        workbook = Workbook()

        def fill_sheet(sheet, data_rows: list[dict]) -> None:
            sheet.sheet_view.rightToLeft = True
            sheet.append(CSV_COLUMNS)
            for cell in sheet[1]:
                cell.font = Font(bold=True)
            for row in data_rows:
                sheet.append([row.get(column, "") for column in CSV_COLUMNS])
            sheet.freeze_panes = "A2"

        # 1) السجل الكامل
        full = workbook.active
        full.title = "السجل الكامل"
        fill_sheet(full, rows)

        # 2) الإحصاءات
        stats = workbook.create_sheet("الإحصاءات")
        stats.sheet_view.rightToLeft = True
        stats.append(["إجمالي الحوادث", len(rows)])
        stats.append([])

        def block(title: str, key_name: str, key_func) -> None:
            stats.append([title])
            stats.append([key_name, "عدد الحوادث", "القتلى", "المصابين"])
            buckets: dict[str, dict] = {}
            for row in rows:
                label = key_func(row)
                bucket = buckets.setdefault(label, {"n": 0, "k": 0, "i": 0})
                bucket["n"] += 1
                bucket["k"] += to_int(row.get("killed")) or 0
                bucket["i"] += to_int(row.get("injured")) or 0
            for label in sorted(buckets):
                bucket = buckets[label]
                stats.append([label, bucket["n"], bucket["k"], bucket["i"]])
            stats.append([])

        block("الحوادث لكل يوم", "اليوم", lambda r: r.get("date_collected") or UNKNOWN)
        block("الحوادث لكل فئة", "الفئة", lambda r: r.get("category") or UNKNOWN)
        block("الحوادث لكل دولة", "الدولة", lambda r: r.get("country") or UNKNOWN)

        # 3) شيت لكل يوم باسم تاريخه
        days = sorted({r.get("date_collected") or UNKNOWN for r in rows})
        for day in days:
            if day == UNKNOWN:
                continue
            sheet = workbook.create_sheet(day[:31])
            fill_sheet(sheet, [r for r in rows if r.get("date_collected") == day])

        workbook.save(str(target))
        return {"status": "ok", "file": str(target), "rows": len(rows), "days": len(days)}

    def _write_docx(self, path: Path, rows: list[dict], title: str) -> None:
        try:
            from docx import Document
        except ImportError as exc:  # رسالة واضحة بدل Crash
            raise RuntimeError(
                "مكتبة python-docx مش متسطّبة. شغّل: pip install -r requirements.txt"
            ) from exc

        doc = Document()
        doc.add_heading(title, level=1)
        doc.add_paragraph(f"عدد الحوادث: {len(rows)} — تاريخ التصدير: {today_iso()}")

        by_cat: dict[str, int] = {}
        for row in rows:
            by_cat[row.get("category", UNKNOWN)] = by_cat.get(row.get("category", UNKNOWN), 0) + 1
        doc.add_heading("الحصر حسب الفئة", level=2)
        summary = doc.add_table(rows=1, cols=2)
        summary.style = "Table Grid"
        summary.rows[0].cells[0].text = "الفئة"
        summary.rows[0].cells[1].text = "العدد"
        for label, count in sorted(by_cat.items(), key=lambda kv: -kv[1]):
            cells = summary.add_row().cells
            cells[0].text, cells[1].text = label, str(count)

        doc.add_heading("الحوادث", level=2)
        columns = [
            ("incident_date", "التاريخ"),
            ("country", "الدولة"),
            ("place", "المكان"),
            ("category", "الفئة"),
            ("weapon_type", "السلاح"),
            ("party", "الجهة"),
            ("target", "الهدف"),
            ("killed", "القتلى"),
            ("injured", "المصابين"),
            ("verification", "التحقق"),
            ("source_name", "المصدر"),
        ]
        table = doc.add_table(rows=1, cols=len(columns))
        table.style = "Table Grid"
        for i, (_, label) in enumerate(columns):
            table.rows[0].cells[i].text = label
        for row in rows:
            cells = table.add_row().cells
            for i, (key, _) in enumerate(columns):
                cells[i].text = str(row.get(key, UNKNOWN))
        doc.save(str(path))
