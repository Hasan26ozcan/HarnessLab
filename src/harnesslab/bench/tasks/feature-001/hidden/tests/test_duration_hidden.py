import unittest

from duration import parse_duration


class HiddenTests(unittest.TestCase):
    def test_days(self):
        self.assertEqual(parse_duration("1d"), 86400)

    def test_all_units(self):
        self.assertEqual(parse_duration("1d2h3m4s"), 93784)

    def test_whitespace_is_ignored(self):
        self.assertEqual(parse_duration("  5m \n"), 300)

    def test_zero(self):
        self.assertEqual(parse_duration("0s"), 0)

    def test_skipping_units_is_allowed(self):
        self.assertEqual(parse_duration("2d5s"), 172805)

    def test_returns_int(self):
        self.assertIsInstance(parse_duration("1m"), int)

    def test_empty_is_invalid(self):
        for text in ["", "   "]:
            with self.assertRaises(ValueError):
                parse_duration(text)

    def test_missing_unit_is_invalid(self):
        for text in ["10", "1h30"]:
            with self.assertRaises(ValueError):
                parse_duration(text)

    def test_unknown_unit_is_invalid(self):
        with self.assertRaises(ValueError):
            parse_duration("5x")

    def test_repeated_or_out_of_order_units_are_invalid(self):
        for text in ["1h1h", "1m1h", "30s1m"]:
            with self.assertRaises(ValueError):
                parse_duration(text)

    def test_negative_or_fractional_is_invalid(self):
        for text in ["-5s", "1.5h", "h", "1h 30m"]:
            with self.assertRaises(ValueError):
                parse_duration(text)


if __name__ == "__main__":
    unittest.main()
