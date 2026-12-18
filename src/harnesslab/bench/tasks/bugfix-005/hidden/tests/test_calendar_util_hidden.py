import unittest

from calendar_util import add_months, days_in_month, is_leap_year


class HiddenLeapYearTests(unittest.TestCase):
    def test_century_years(self):
        self.assertFalse(is_leap_year(1900))
        self.assertFalse(is_leap_year(2100))
        self.assertTrue(is_leap_year(2000))
        self.assertTrue(is_leap_year(1600))
        self.assertTrue(is_leap_year(2400))

    def test_ordinary_years(self):
        self.assertTrue(is_leap_year(2020))
        self.assertFalse(is_leap_year(2023))
        self.assertFalse(is_leap_year(2019))

    def test_february_follows_the_rule(self):
        self.assertEqual(days_in_month(1900, 2), 28)
        self.assertEqual(days_in_month(2000, 2), 29)
        self.assertEqual(days_in_month(2023, 2), 28)

    def test_other_months_and_invalid_months(self):
        self.assertEqual(days_in_month(2023, 4), 30)
        self.assertEqual(days_in_month(2023, 12), 31)
        for month in (0, 13, -1):
            with self.assertRaises(ValueError):
                days_in_month(2023, month)


class HiddenAddMonthsTests(unittest.TestCase):
    def test_landing_in_december(self):
        self.assertEqual(add_months(2023, 11, 15, 1), (2023, 12, 15))
        self.assertEqual(add_months(2023, 1, 5, 11), (2023, 12, 5))

    def test_crossing_into_the_next_year(self):
        self.assertEqual(add_months(2023, 12, 15, 1), (2024, 1, 15))
        self.assertEqual(add_months(2023, 11, 30, 3), (2024, 2, 29))

    def test_negative_months(self):
        self.assertEqual(add_months(2024, 1, 15, -1), (2023, 12, 15))
        self.assertEqual(add_months(2024, 3, 31, -1), (2024, 2, 29))
        self.assertEqual(add_months(2024, 12, 1, -12), (2023, 12, 1))

    def test_day_is_clamped_to_the_target_month(self):
        self.assertEqual(add_months(2023, 1, 31, 1), (2023, 2, 28))
        self.assertEqual(add_months(2024, 1, 31, 1), (2024, 2, 29))
        self.assertEqual(add_months(2023, 3, 31, 1), (2023, 4, 30))

    def test_multi_year_moves_and_zero(self):
        self.assertEqual(add_months(2020, 2, 29, 12), (2021, 2, 28))
        self.assertEqual(add_months(2020, 2, 29, 48), (2024, 2, 29))
        self.assertEqual(add_months(2023, 6, 9, 0), (2023, 6, 9))
        self.assertEqual(add_months(2023, 6, 9, -30), (2020, 12, 9))


if __name__ == "__main__":
    unittest.main()
