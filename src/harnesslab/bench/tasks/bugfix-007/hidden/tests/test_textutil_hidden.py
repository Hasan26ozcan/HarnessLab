import unittest

from textutil import slugify


class HiddenTests(unittest.TestCase):
    def test_runs_of_separators_become_one_hyphen(self):
        self.assertEqual(slugify("Rock & Roll"), "rock-roll")
        self.assertEqual(slugify("a   b"), "a-b")
        self.assertEqual(slugify("a - b"), "a-b")

    def test_leading_and_trailing_separators_are_removed(self):
        self.assertEqual(slugify("  Hello!  "), "hello")
        self.assertEqual(slugify("--x--"), "x")

    def test_accents_are_folded(self):
        self.assertEqual(slugify("Caf\u00e9 au lait"), "cafe-au-lait")
        self.assertEqual(slugify("Na\u00efve fa\u00e7ade"), "naive-facade")
        self.assertEqual(slugify("\u00c5ngstr\u00f6m"), "angstrom")
        self.assertEqual(slugify("Se\u00f1or"), "senor")

    def test_digits_and_underscores(self):
        self.assertEqual(slugify("Route 66"), "route-66")
        self.assertEqual(slugify("snake_case_name"), "snake-case-name")

    def test_nothing_usable_gives_the_empty_string(self):
        for text in ["", "   ", "!!!", "\u65e5\u672c\u8a9e"]:
            self.assertEqual(slugify(text), "")

    def test_characters_without_an_ascii_form_are_dropped_between_words(self):
        self.assertEqual(slugify("\u65e5\u672c\u8a9e text"), "text")

    def test_mixed_case_is_lowercased(self):
        self.assertEqual(slugify("MiXeD CaSe"), "mixed-case")


if __name__ == "__main__":
    unittest.main()
