import unittest

from wordfreq import top_words, word_frequencies


class HiddenTests(unittest.TestCase):
    def test_case_insensitive_counting(self):
        self.assertEqual(word_frequencies("The the THE"), {"the": 3})

    def test_apostrophes_are_part_of_words(self):
        self.assertEqual(word_frequencies("Don't don't stop"), {"don't": 2, "stop": 1})

    def test_empty_text(self):
        self.assertEqual(word_frequencies(""), {})
        self.assertEqual(top_words("", 3), [])

    def test_ties_are_alphabetical(self):
        self.assertEqual(top_words("pear apple fig", 3), [("apple", 1), ("fig", 1), ("pear", 1)])

    def test_ties_alphabetical_after_lowercasing(self):
        self.assertEqual(top_words("Zebra apple Apple zebra", 2), [("apple", 2), ("zebra", 2)])

    def test_ties_cut_at_n(self):
        self.assertEqual(top_words("c b a", 2), [("a", 1), ("b", 1)])

    def test_n_larger_than_vocabulary(self):
        self.assertEqual(top_words("a a b", 10), [("a", 2), ("b", 1)])

    def test_n_zero(self):
        self.assertEqual(top_words("a b", 0), [])


if __name__ == "__main__":
    unittest.main()
