import unittest

from main import summarize_totals


class SummarizeTotalsTests(unittest.TestCase):
    def test_uses_only_verified_rows_shared_with_reports(self):
        day_rows = [
            {"verify_status": "verified", "country_code": "SA", "killed": 2, "injured": 4, "url": "https://example.test/a"},
            {"verify_status": "corrected", "country_code": "PS", "killed": None, "injured": 6, "url": "https://example.test/b"},
            {"verify_status": "needs_review", "country_code": "RU", "killed": 99, "injured": 99, "url": "https://example.test/pending"},
            {"verify_status": "removed", "country_code": "AF", "killed": 50, "injured": 50, "url": "https://example.test/removed"},
        ]
        year_rows = day_rows + [
            {"verify_status": "verified", "country_code": "YE", "killed": 3, "injured": 3, "url": "https://example.test/c"},
        ]

        self.assertEqual(
            summarize_totals(day_rows, year_rows),
            {
                "day_incidents": 2,
                "day_killed": 2,
                "day_injured": 10,
                "day_countries": 2,
                "year_incidents": 3,
                "year_killed": 5,
                "year_injured": 13,
                "year_countries": 3,
                "with_source": 3,
            },
        )


if __name__ == "__main__":
    unittest.main()
