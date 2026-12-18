import unittest

from calendar_util import add_months, days_in_month, is_leap_year


class VisibleTests(unittest.TestCase):
    def test_a_regular_leap_year(self):
        self.assertTrue(is_leap_year(2024))

    def test_days_in_a_long_month(self):
        self.assertEqual(days_in_month(2023, 1), 31)

    def test_add_months_within_a_year(self):
        self.assertEqual(add_months(2023, 5, 10, 2), (2023, 7, 10))


if __name__ == "__main__":
    unittest.main()
