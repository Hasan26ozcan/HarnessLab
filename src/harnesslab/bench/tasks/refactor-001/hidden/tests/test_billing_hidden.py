import unittest
import warnings

import billing
from orders import order_summary
from report import grand_total_line, receipt_line


class HiddenTests(unittest.TestCase):
    def test_order_total_is_the_renamed_function(self):
        from billing import order_total  # imported here so a missing name fails only this test

        self.assertEqual(order_total([(500, 2), (250, 4)], 0.25), 2500)
        self.assertEqual(order_total([(100, 3)]), 300)
        self.assertEqual(order_total([]), 0)
        self.assertEqual(billing.order_total([(100, 1)], 0.5), 150)

    def test_the_old_name_still_works_and_warns(self):
        with self.assertWarns(DeprecationWarning):
            result = billing.calc_total([(500, 2), (250, 4)], 0.25)
        self.assertEqual(result, 2500)

    def test_the_old_name_keeps_its_default_tax_rate(self):
        with self.assertWarns(DeprecationWarning):
            self.assertEqual(billing.calc_total([(100, 3)]), 300)

    def test_callers_do_not_use_the_deprecated_name(self):
        with warnings.catch_warnings():
            warnings.simplefilter("error", DeprecationWarning)
            order_summary("A1", [(500, 2)], 0.25)
            receipt_line("pen", 250, 4, 0.5)
            grand_total_line([[(500, 2)], [(250, 4)]], 0.25)

    def test_outputs_are_unchanged(self):
        self.assertEqual(
            order_summary("B2", [(1000, 1), (500, 2)], 0.5),
            {"id": "B2", "units": 3, "total": 3000},
        )
        self.assertEqual(receipt_line("ink", 400, 5, 0.25), "ink: 2500")
        self.assertEqual(grand_total_line([[(500, 2)], [(250, 4)]], 0.25), "TOTAL: 2500")
        self.assertEqual(grand_total_line([]), "TOTAL: 0")


if __name__ == "__main__":
    unittest.main()
