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


class TestTelegramSend(unittest.TestCase):
    """اختبار مسار الإرسال كامل (getUpdates + sendMessage) من غير شبكة."""

    class _Resp:
        def __init__(self, payload, status=200):
            self._p = payload
            self.status_code = status
            self.text = "ok"

        def json(self):
            return self._p

    def test_send_uses_resolved_chat_and_posts_each_message(self):
        from unittest.mock import patch
        import report.telegram_notify as tn

        tn._CHAT_ID_CACHE = None
        posted = []

        def fake_post(url, **kwargs):
            posted.append((url, kwargs))
            return self._Resp({"ok": True})

        def fake_get(url, **kwargs):
            return self._Resp({"ok": True, "result": [{"update_id": 9, "message": {"chat": {"id": 4242}}}]})

        with patch.dict("os.environ", {"TELEGRAM_BOT_TOKEN": "123:abc"}, clear=False), \
             patch.object(tn, "_saved_chat_id", return_value=""), \
             patch.object(tn, "save_chat_id", return_value=None), \
             patch.object(tn.requests, "get", side_effect=fake_get), \
             patch.object(tn.requests, "post", side_effect=fake_post):
            os.environ.pop("TELEGRAM_CHAT_ID", None)
            sent = tn.send(["رسالة أولى", "رسالة تانية"])

        self.assertEqual(sent, 2)
        self.assertEqual(len(posted), 2)
        self.assertIn("sendMessage", posted[0][0])
        self.assertEqual(posted[0][1]["json"]["chat_id"], "4242")

    def test_saved_chat_id_beats_getupdates(self):
        """الـchat id المحفوظ في state له الأولوية على getUpdates (عشان التشغيل الآلي)."""
        from unittest.mock import patch
        import report.telegram_notify as tn

        tn._CHAT_ID_CACHE = None
        posted = []

        def fake_post(url, **kwargs):
            posted.append((url, kwargs))
            return self._Resp({"ok": True})

        with patch.dict("os.environ", {"TELEGRAM_BOT_TOKEN": "123:abc"}, clear=False), \
             patch.object(tn, "_saved_chat_id", return_value="9999"), \
             patch.object(tn, "save_chat_id", return_value=None), \
             patch.object(tn.requests, "post", side_effect=fake_post):
            os.environ.pop("TELEGRAM_CHAT_ID", None)
            tn.send(["رسالة"])

        self.assertEqual(posted[0][1]["json"]["chat_id"], "9999")

    def test_send_without_token_is_skipped(self):
        import report.telegram_notify as tn

        from unittest.mock import patch

        with patch.dict("os.environ", {}, clear=False):
            os.environ.pop("TELEGRAM_BOT_TOKEN", None)
            self.assertEqual(tn.send(["x"]), 0)


class TestBotCommands(unittest.TestCase):
    def test_parse(self):
        from bot.commands import parse_command

        self.assertEqual(parse_command("/today"), "today")
        self.assertEqual(parse_command("/TODAY@Tertrist_bot"), "today")
        self.assertEqual(parse_command("/arab"), "arab")
        self.assertEqual(parse_command("/stats"), "stats")
        self.assertEqual(parse_command("/help"), "help")
        self.assertEqual(parse_command("مرحبا"), "unknown")
        self.assertEqual(parse_command("/whatever"), "unknown")

    def test_arab_states_count(self):
        from bot.commands import ARAB_STATES

        self.assertEqual(len(ARAB_STATES), 22)
        self.assertIn("PS", ARAB_STATES)
        self.assertNotIn("IL", ARAB_STATES)


class TestMonthCommand(unittest.TestCase):
    def test_parse_month(self):
        from bot.commands import parse_command_full

        self.assertEqual(parse_command_full("/month 2027-01"), ("month", "2027-01"))
        self.assertEqual(parse_command_full("/month@Tertrist_bot 2026-12"), ("month", "2026-12"))
        self.assertEqual(parse_command_full("/monthly"), ("monthly", ""))
        self.assertEqual(parse_command_full("/month")[0], "month")

    def test_month_label(self):
        from bot.commands import month_label

        self.assertEqual(month_label("2027-01"), "يناير 2027")
        self.assertEqual(month_label("2026-12"), "ديسمبر 2026")
