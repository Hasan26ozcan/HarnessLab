import unittest

from inventory import add_item, tag_item


class HiddenTests(unittest.TestCase):
    def test_separate_calls_get_separate_inventories(self):
        first = add_item("pear")
        second = add_item("plum")
        self.assertEqual(first, {"pear": 1})
        self.assertEqual(second, {"plum": 1})
        self.assertIsNot(first, second)

    def test_default_quantity_is_one_and_amounts_accumulate(self):
        stock = {}
        add_item("fig", inventory=stock)
        add_item("fig", 4, stock)
        self.assertEqual(stock, {"fig": 5})

    def test_the_given_inventory_is_returned_and_updated_even_if_empty(self):
        stock = {}
        result = add_item("kiwi", 2, stock)
        self.assertIs(result, stock)
        self.assertEqual(stock, {"kiwi": 2})

    def test_tag_item_does_not_modify_its_argument(self):
        tags = ["a", "b"]
        result = tag_item("c", tags)
        self.assertEqual(tags, ["a", "b"])
        self.assertEqual(result, ["a", "b", "c"])
        self.assertIsNot(result, tags)

    def test_tag_item_calls_do_not_share_state(self):
        self.assertEqual(tag_item("one"), ["one"])
        self.assertEqual(tag_item("two"), ["two"])

    def test_tag_item_with_an_empty_list(self):
        self.assertEqual(tag_item("z", []), ["z"])


if __name__ == "__main__":
    unittest.main()
