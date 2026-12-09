import unittest

from cart import cart_total
from pricing import apply_discount


class VisibleTests(unittest.TestCase):
    def test_exact_discount(self):
        self.assertEqual(apply_discount(1000, 10), 900)

    def test_no_discount(self):
        self.assertEqual(cart_total([(500, 2)]), 1000)


if __name__ == "__main__":
    unittest.main()
