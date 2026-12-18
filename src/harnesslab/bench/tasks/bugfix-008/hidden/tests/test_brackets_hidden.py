import unittest

from brackets import is_balanced


class HiddenTests(unittest.TestCase):
    def test_wrong_order_of_the_same_kind(self):
        self.assertFalse(is_balanced(")("))
        self.assertFalse(is_balanced("())("))

    def test_interleaved_kinds(self):
        self.assertFalse(is_balanced("([)]"))
        self.assertFalse(is_balanced("{[}]"))

    def test_mismatched_kinds(self):
        self.assertFalse(is_balanced("(]"))
        self.assertFalse(is_balanced("{)"))

    def test_unopened_and_unclosed(self):
        self.assertFalse(is_balanced("]"))
        self.assertFalse(is_balanced("(("))
        self.assertFalse(is_balanced("())"))

    def test_balanced_inputs(self):
        for text in ["", "{[()()]}", "()[]{}", "((()))"]:
            self.assertTrue(is_balanced(text), text)

    def test_other_characters_are_ignored(self):
        self.assertTrue(is_balanced("a(b)c"))
        self.assertTrue(is_balanced("no brackets here"))
        self.assertTrue(is_balanced("f(x[1], {y: 2})"))
        self.assertFalse(is_balanced("f(x[1)]"))


if __name__ == "__main__":
    unittest.main()
