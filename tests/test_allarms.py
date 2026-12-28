"""اختبارات الرصد اليومي الشامل: الصفقات، الحوادث، والتقارير التلاتة (بدون إنترنت)."""
from __future__ import annotations

import tempfile
import zipfile
from pathlib import Path

import pytest

from allarms import deals_report, news_extract, report_incidents
from allarms.config_legacy import (
    ILLEGAL, LEGALITY_UNKNOWN, NEEDS_REVIEW, UNKNOWN, VERIFIED,
)
from allarms.deals import DealStore, normalize_legality
from allarms.fr import parse_fr_notice
from allarms.incidents import IncidentStore

FR_SAMPLE = """
<html><body><pre>
[Federal Register Volume 91, Number 223 (Friday, November 20, 2026)]
DEPARTMENT OF DEFENSE
[Transmittal No. 26-103]
Arms Sales Notification
SUPPLEMENTARY INFORMATION: This 36(b) arms sales notification is published
Transmittal No. RSAT 26-103
Notice of Proposed Issuance of Letter of Offer Pursuant to Section 36(b)(1)
    (i) Prospective Purchaser: Government of Australia
    (ii) Total Estimated Value:
Major Defense Equipment*................  $ 0
Other...................................  $300 million
  TOTAL.................................  $300 million
    (iii) Description and Quantity or Quantities of Articles or
Services under Consideration for Purchase:
Major Defense Equipment* (MDE):
    None
Non-MDE:
    The following non-MDE items will be included: Theater Mission Planning
    Center (TMPC) and associated communications systems.
    (iv) Military Department: Navy (AT-P-FBT)
    (v) Prior Related Cases, if any: AT-P-LGJ
</pre></body></html>
"""


def test_parse_fr_notice_extracts_fields():
    parsed = parse_fr_notice(FR_SAMPLE)
    assert parsed["buyer"] == "Government of Australia"
    assert parsed["value_amount"] == "300000000"
    assert parsed["currency"] == "USD"
    assert parsed["status"] == "إخطار للكونجرس"
    assert "TMPC" in parsed["weapon_system"]


def test_seizure_is_illegal_and_unsupported_claim_is_unknown():
    assert normalize_legality("", "ضبط شحنة أسلحة", "ضبطية", "ضبطية رسمية") == ILLEGAL
    # ادعاء «غير مشروعة» من غير دليل في النص بيرجع «غير مسجل»
    assert normalize_legality("غير مشروعة", "صفقة عادية معلنة", "توقيع عقد", "غير مسجل") == LEGALITY_UNKNOWN


def test_incident_store_fills_unknown_and_defaults_verification():
    store = IncidentStore(Path(tempfile.mkdtemp()) / "incidents.csv")
    result = store.add({"incident_date": "2026-12-24", "country": "السودان", "place": "الفاشر",
                        "category": "أسلحة متفجرة", "killed": "12", "source_url": "https://a.example/1"})
    assert result["status"] == "saved"
    assert result["id"] == "INC-0001"
    assert result["row"]["injured"] == UNKNOWN
    assert result["row"]["verification"] == NEEDS_REVIEW


def test_incident_duplicate_is_not_added_twice():
    store = IncidentStore(Path(tempfile.mkdtemp()) / "incidents.csv")
    base = {"incident_date": "2026-12-24", "country": "السودان", "place": "الفاشر",
            "category": "أسلحة متفجرة", "source_url": "https://a.example/1"}
    store.add(dict(base))
    again = store.add({**base, "source_url": "https://b.example/2"})
    assert again["status"] == "duplicate"


def test_incident_report_has_clickable_link_per_row():
    tmp = Path(tempfile.mkdtemp())
    store = IncidentStore(tmp / "incidents.csv")
    store.add({"incident_date": "2026-12-24", "country": "السودان", "place": "الفاشر",
               "category": "أسلحة متفجرة", "weapon_type": "صاروخ", "killed": "3",
               "source_name": "UN News", "source_url": "https://news.un.org/x",
               "verification": VERIFIED, "date_collected": "2026-12-24"})
    old = report_incidents.REPORTS_DIR
    report_incidents.REPORTS_DIR = tmp
    try:
        result = report_incidents.build_daily_report(store, "2026-12-24")
    finally:
        report_incidents.REPORTS_DIR = old
    with zipfile.ZipFile(result["docx"]) as archive:
        rels = archive.read("word/_rels/document.xml.rels").decode()
        body = archive.read("word/document.xml").decode()
    assert "https://news.un.org/x" in rels
    assert "w:hyperlink" in body


def test_deals_and_illicit_reports_build_with_links():
    tmp = Path(tempfile.mkdtemp())
    store = DealStore(tmp / "deals.csv")
    store.add({"deal_date": "2026-11-20", "seller": "الولايات المتحدة (DSCA / وزارة الدفاع)",
               "buyer": "Government of Australia", "weapon_system": "TMPC",
               "value_as_stated": "$300 million", "status": "إخطار للكونجرس",
               "legality": "مشروعة (معلنة/مرخصة)", "source_name": "Federal Register (DSCA)",
               "source_url": "https://www.federalregister.gov/documents/2026/11/20/2026-23656/x",
               "date_collected": "2026-12-24", "verification": VERIFIED})
    store.add({"deal_date": "2026-12-20", "seller": "شركة", "buyer": "جماعة مسلحة",
               "buyer_type": "جماعة مسلحة", "status": "ضبطية", "legality": "غير مشروعة",
               "legality_reason": "تهريب", "weapon_system": "بنادق",
               "source_name": "InSight Crime", "source_url": "https://insightcrime.org/y",
               "date_collected": "2026-12-24"})
    old_reports = deals_report.REPORTS_DIR
    deals_report.REPORTS_DIR = tmp
    try:
        daily = deals_report.build_daily_deals_report(store, "2026-12-24")
        illicit = deals_report.build_illicit_report(store, "2026-12-24")
    finally:
        deals_report.REPORTS_DIR = old_reports
    assert daily["rows"] == 2
    assert illicit["rows"] == 1
    for path in (daily["docx"], illicit["docx"]):
        with zipfile.ZipFile(path) as archive:
            rels = archive.read("word/_rels/document.xml.rels").decode()
            body = archive.read("word/document.xml").decode()
        assert "w:hyperlink" in body
        assert "http" in rels


class _FakeExtractor:
    """مستخرج وهمي للدولة والمكان والضحايا (بدون إنترنت)."""

    countries = [{"ar": "السودان", "alias_pats": [__import__("re").compile("السودان")],
                  "city_pats": [(__import__("re").compile("الفاشر"), "الفاشر")]}]

    def country(self, text, hint="", title=""):
        return ("السودان", "SD") if "السودان" in text else ("", "")

    def place(self, text, code):
        return "الفاشر" if "الفاشر" in text else "غير محدد"

    def casualties(self, text):
        return (5, 12, "")


def test_news_extract_builds_incident_row():
    cats = __import__("allarms.config", fromlist=["categories"]).categories()
    article = {"title": "غارة جوية على سوق في الفاشر بالسودان",
               "summary": "مقتل 5 وإصابة 12 في قصف مدفعي", "url": "https://example.com/a",
               "source_name": "Test", "published": "2026-12-24T10:00:00"}
    row = news_extract.incident_record(article, _FakeExtractor(), cats, "2026-12-24")
    assert row is not None
    assert row["category"] == "أسلحة متفجرة"
    assert row["country"] == "السودان"
    assert row["killed"] == 5
    assert row["date_collected"] == "2026-12-24"
