"""اختبار تحويل تقرير وورد لـPDF (بيتخطى لو LibreOffice مش متسطّب)."""
import glob
import os
import tempfile
import unittest

from report.pdf_export import docx_to_pdf, find_soffice

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class PdfExportTest(unittest.TestCase):
    def test_convert_latest_report(self):
        if not find_soffice():
            self.skipTest("LibreOffice مش متسطّب على الجهاز")
        reports = sorted(glob.glob(os.path.join(ROOT, "reports", "*.docx")))
        if not reports:
            self.skipTest("مفيش تقارير وورد في reports/")
        with tempfile.TemporaryDirectory() as tmp:
            pdf = docx_to_pdf(reports[-1], out_dir=tmp)
            self.assertTrue(pdf, "التحويل رجع فاضي")
            self.assertTrue(os.path.getsize(pdf) > 5000, "ملف الـPDF صغير أوي")

    def test_missing_file_returns_empty(self):
        self.assertEqual(docx_to_pdf("/tmp/does-not-exist-xyz.docx"), "")


if __name__ == "__main__":
    unittest.main()
