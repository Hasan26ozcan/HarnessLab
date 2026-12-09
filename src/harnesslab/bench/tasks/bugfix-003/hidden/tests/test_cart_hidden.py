import unittest

from cart import cart_total
from pricing import apply_discount


class HiddenPricingTests(unittest.TestCase):
    def test_rounds_to_nearest_cent(self):
        # 999 * 0.90 = 899.1 -> 899
        self.assertEqual(apply_discount(999, 10), 899)

    def test_exact_half_rounds_up(self):
        # 1 * 0.50 = 0.5 -> 1 ; 995 * 0.90 = 895.5 -> 896
        self.assertEqual(apply_discount(1, 50), 1)
        self.assertEqual(apply_discount(995, 10), 896)

    def test_boundaries(self):
        self.assertEqual(apply_discount(0, 25), 0)
        self.assertEqual(apply_discount(777, 0), 777)
        self.assertEqual(apply_discount(777, 100), 0)

    def test_rounds_up_above_half(self):
        # 333 * 0.67 = 223.11 -> 223 ; 333 * 0.33 = 109.89 -> 110
        self.assertEqual(apply_discount(333, 33), 223)
        self.assertEqual(apply_discount(333, 67), 110)


class HiddenCartTests(unittest.TestCase):
    def test_discount_is_applied_once_to_the_subtotal(self):
        # subtotal 2985 * 0.90 = 2686.5 -> 2687 (per-unit rounding would give 2688)
        self.assertEqual(cart_total([(995, 3)], 10), 2687)

    def test_mixed_items(self):
        # subtotal 333*3 + 1 = 1000 ; 1000 * 0.67 = 670
        self.assertEqual(cart_total([(333, 3), (1, 1)], 33), 670)

    def test_empty_cart(self):
        self.assertEqual(cart_total([], 20), 0)

    def test_no_discount_is_the_plain_subtotal(self):
        self.assertEqual(cart_total([(250, 4), (99, 1)]), 1099)


if __name__ == "__main__":
    unittest.main()
