import unittest

from lru import LRUCache


class HiddenTests(unittest.TestCase):
    def test_evicts_the_least_recently_used_key(self):
        cache = LRUCache(2)
        cache.put("a", 1)
        cache.put("b", 2)
        cache.put("c", 3)
        self.assertNotIn("a", cache)
        self.assertEqual(cache.keys(), ["b", "c"])
        self.assertEqual(len(cache), 2)

    def test_get_counts_as_a_use(self):
        cache = LRUCache(2)
        cache.put("a", 1)
        cache.put("b", 2)
        cache.get("a")
        cache.put("c", 3)
        self.assertIn("a", cache)
        self.assertNotIn("b", cache)

    def test_updating_a_key_counts_as_a_use_and_replaces_the_value(self):
        cache = LRUCache(2)
        cache.put("a", 1)
        cache.put("b", 2)
        cache.put("a", 10)
        cache.put("c", 3)
        self.assertEqual(cache.get("a"), 10)
        self.assertNotIn("b", cache)

    def test_updating_a_full_cache_evicts_nothing(self):
        cache = LRUCache(2)
        cache.put("a", 1)
        cache.put("b", 2)
        cache.put("b", 3)
        self.assertEqual(len(cache), 2)
        self.assertEqual(cache.keys(), ["a", "b"])

    def test_membership_and_keys_do_not_count_as_uses(self):
        cache = LRUCache(2)
        cache.put("a", 1)
        cache.put("b", 2)
        self.assertIn("a", cache)
        cache.keys()
        cache.put("c", 3)
        self.assertNotIn("a", cache)

    def test_keys_are_ordered_least_recently_used_first(self):
        cache = LRUCache(3)
        for key in "abc":
            cache.put(key, key)
        cache.get("a")
        self.assertEqual(cache.keys(), ["b", "c", "a"])

    def test_capacity_one(self):
        cache = LRUCache(1)
        cache.put("a", 1)
        cache.put("b", 2)
        self.assertEqual(cache.keys(), ["b"])

    def test_invalid_capacity(self):
        for capacity in (0, -1):
            with self.assertRaises(ValueError):
                LRUCache(capacity)

    def test_a_missing_key_is_not_added_by_get(self):
        cache = LRUCache(2)
        cache.get("ghost")
        self.assertEqual(len(cache), 0)
        self.assertNotIn("ghost", cache)

    def test_falsy_and_none_values_are_stored(self):
        cache = LRUCache(3)
        cache.put("zero", 0)
        cache.put("none", None)
        cache.put("empty", "")
        self.assertIn("none", cache)
        self.assertEqual(cache.get("zero", "default"), 0)
        self.assertIsNone(cache.get("none", "default"))
        self.assertEqual(cache.get("empty", "default"), "")


if __name__ == "__main__":
    unittest.main()
