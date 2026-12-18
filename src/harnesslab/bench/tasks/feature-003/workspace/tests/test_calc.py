import unittest

from calc import evaluate


class VisibleTests(unittest.TestCase):
    def test_addition(self):
        self.assertEqual(evaluate("1 + 2"), 3)

    def test_multiplication_then_addition(self):
        self.assertEqual(evaluate("2 * 3 + 4"), 10)


if __name__ == "__main__":
    unittest.main()
