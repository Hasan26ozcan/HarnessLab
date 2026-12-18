import unittest

from brackets import is_balanced


class VisibleTests(unittest.TestCase):
    def test_simple_pair(self):
        self.assertTrue(is_balanced("()"))

    def test_nested_kinds(self):
        self.assertTrue(is_balanced("([]{})"))

    def test_unclosed(self):
        self.assertFalse(is_balanced("(()"))


if __name__ == "__main__":
    unittest.main()
