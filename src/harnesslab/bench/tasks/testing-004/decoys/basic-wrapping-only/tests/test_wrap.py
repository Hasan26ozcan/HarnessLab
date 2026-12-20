import unittest

from wrap import wrap_text


class BasicWrapTest(unittest.TestCase):
    def test_empty_text(self):
        self.assertEqual(wrap_text("", 10), [])

    def test_short_text(self):
        self.assertEqual(wrap_text("hello world", 20), ["hello world"])

    def test_wraps_at_a_word_boundary(self):
        self.assertEqual(wrap_text("the quick brown fox", 10), ["the quick", "brown fox"])

    def test_three_lines(self):
        self.assertEqual(
            wrap_text("one two three four five", 9), ["one two", "three", "four five"]
        )

    def test_lines_never_exceed_the_width(self):
        for line in wrap_text("a bb ccc dddd eeeee ffffff", 8):
            self.assertLessEqual(len(line), 8)
