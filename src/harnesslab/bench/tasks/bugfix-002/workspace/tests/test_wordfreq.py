import unittest

from wordfreq import top_words, word_frequencies


class VisibleTests(unittest.TestCase):
    def test_counts_lowercase_words(self):
        self.assertEqual(word_frequencies("a b a"), {"a": 2, "b": 1})

    def test_top_words_by_count(self):
        self.assertEqual(top_words("x y y z z z", 2), [("z", 3), ("y", 2)])


if __name__ == "__main__":
    unittest.main()
