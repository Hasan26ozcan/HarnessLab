import unittest

from lru import LRUCache


class VisibleTests(unittest.TestCase):
    def test_put_then_get(self):
        cache = LRUCache(2)
        cache.put("a", 1)
        self.assertEqual(cache.get("a"), 1)

    def test_len_counts_items(self):
        cache = LRUCache(3)
        cache.put("a", 1)
        cache.put("b", 2)
        self.assertEqual(len(cache), 2)

    def test_missing_key_gives_the_default(self):
        self.assertEqual(LRUCache(1).get("x", "none"), "none")


if __name__ == "__main__":
    unittest.main()
