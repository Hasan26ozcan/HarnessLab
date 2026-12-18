import unittest

from inventory import add_item, tag_item


class VisibleTests(unittest.TestCase):
    def test_add_to_a_given_inventory(self):
        stock = {"apple": 1}
        self.assertEqual(add_item("apple", 2, stock), {"apple": 3})

    def test_tag_item_appends_the_name(self):
        self.assertEqual(tag_item("x", ["a"]), ["a", "x"])


if __name__ == "__main__":
    unittest.main()
