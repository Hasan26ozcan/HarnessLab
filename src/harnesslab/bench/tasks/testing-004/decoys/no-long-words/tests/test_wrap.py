import unittest

from wrap import wrap_text


class WrapWithoutLongWordsTest(unittest.TestCase):
    def test_empty_and_blank(self):
        self.assertEqual(wrap_text("", 10), [])
        self.assertEqual(wrap_text("   ", 10), [])

    def test_short_text(self):
        self.assertEqual(wrap_text("hello world", 20), ["hello world"])

    def test_greedy(self):
        self.assertEqual(wrap_text("the quick brown fox", 10), ["the quick", "brown fox"])

    def test_exact_width(self):
        self.assertEqual(wrap_text("aaa bbb", 7), ["aaa bbb"])

    def test_collapses_whitespace(self):
        self.assertEqual(wrap_text("  a \t b\n\nc  ", 20), ["a b c"])

    def test_invalid_width(self):
        with self.assertRaises(ValueError):
            wrap_text("x", 0)
