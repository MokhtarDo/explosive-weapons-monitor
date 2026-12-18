"""اختبار نافذة التسليم بتوقيت القاهرة (مستقلة عن التوقيت الصيفي)."""
import sys, os
from datetime import datetime
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from main import _in_delivery_window  # noqa: E402
import unittest


class DeliveryWindowTest(unittest.TestCase):
    def test_boundaries(self):
        self.assertFalse(_in_delivery_window(datetime(2026, 12, 18, 19, 44)))
        self.assertTrue(_in_delivery_window(datetime(2026, 12, 18, 19, 45)))
        self.assertTrue(_in_delivery_window(datetime(2026, 12, 18, 20, 30)))
        self.assertFalse(_in_delivery_window(datetime(2026, 12, 18, 20, 31)))


if __name__ == "__main__":
    unittest.main()
