import unittest

from billing import calc_total
from orders import order_summary
from report import receipt_line


class VisibleTests(unittest.TestCase):
    def test_total_with_tax(self):
        self.assertEqual(calc_total([(500, 2), (250, 4)], 0.25), 2500)

    def test_order_summary(self):
        summary = order_summary("A1", [(500, 2), (250, 4)], 0.25)
        self.assertEqual(summary, {"id": "A1", "units": 6, "total": 2500})

    def test_receipt_line(self):
        self.assertEqual(receipt_line("pen", 250, 4), "pen: 1000")


if __name__ == "__main__":
    unittest.main()
