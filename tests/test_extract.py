"""اختبارات سريعة للفلترة والاستخراج (python -m unittest discover tests)."""
import os
import sys
import unittest

import yaml

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from extract.fields import Extractor  # noqa: E402
from extract.filters import Filters  # noqa: E402
from extract.normalize import normalize  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return yaml.safe_load(fh)


class TestFilters(unittest.TestCase):
    def setUp(self):
        self.f = Filters(_load("config/keywords.yml"), _load("config/config.yml"))

    def test_weapon_and_impact(self):
        self.assertTrue(self.f.check("غارة جوية على مستشفى في غزة", "")["ok"])
        self.assertTrue(self.f.check("Airstrike hits hospital in Gaza", "")["ok"])

    def test_rejects_without_impact(self):
        self.assertFalse(self.f.check("قصف مدفعي على موقع عسكري", "")["ok"])

    def test_rejects_without_weapon(self):
        self.assertFalse(self.f.check("مغارة سياحية في الصحراء", "")["ok"])

    def test_arabic_prefix(self):
        self.assertTrue(self.f.check("القصف المدفعي على سوق شعبي", "")["ok"])


class TestFields(unittest.TestCase):
    def setUp(self):
        self.ex = Extractor(_load("config/keywords.yml"), _load("config/gazetteer.yml"))

    def test_country_by_city(self):
        text = normalize("غارة إسرائيلية على مخيم جباليا شمال غزة")
        country, code = self.ex.country(text)
        self.assertEqual(code, "PS")

    def test_casualties_arabic(self):
        killed, injured, _ = self.ex.casualties(normalize("مقتل 12 وإصابة 30"))
        self.assertEqual((killed, injured), (12, 30))

    def test_casualties_english(self):
        killed, injured, _ = self.ex.casualties(normalize("12 killed and 30 wounded"))
        self.assertEqual((killed, injured), (12, 30))

    def test_no_invention(self):
        killed, injured, _ = self.ex.casualties(normalize("قصف على سوق شعبي"))
        self.assertIsNone(killed)
        self.assertIsNone(injured)

    def test_party(self):
        self.assertIn("الدعم السريع", self.ex.party(normalize("قصف من قوات الدعم السريع")))


if __name__ == "__main__":
    unittest.main()


class TestTelegramChatId(unittest.TestCase):
    """اختبار استخراج chat id أوتوماتيك من getUpdates (لو السر مش موجود)."""

    class _Resp:
        def __init__(self, payload):
            self._p = payload

        def json(self):
            return self._p

    def test_picks_latest_update(self):
        from unittest.mock import patch
        import report.telegram_notify as tn

        payload = {"ok": True, "result": [
            {"update_id": 100, "message": {"chat": {"id": 111}}},
            {"update_id": 105, "message": {"chat": {"id": 222}}},
        ]}
        with patch.object(tn.requests, "get", return_value=self._Resp(payload)):
            self.assertEqual(tn._chat_id_from_updates("x:y"), "222")

    def test_no_messages(self):
        from unittest.mock import patch
        import report.telegram_notify as tn

        with patch.object(tn.requests, "get", return_value=self._Resp({"ok": True, "result": []})):
            self.assertEqual(tn._chat_id_from_updates("x:y"), "")
