import unittest

from config import deep_merge
from loader import load_settings


class VisibleTests(unittest.TestCase):
    def test_nested_values_are_merged(self):
        merged = deep_merge({"a": {"x": 1, "y": 2}}, {"a": {"y": 3}})
        self.assertEqual(merged, {"a": {"x": 1, "y": 3}})

    def test_user_settings_override_defaults(self):
        settings = load_settings({"server": {"port": 9000}})
        self.assertEqual(settings["server"], {"host": "localhost", "port": 9000})


if __name__ == "__main__":
    unittest.main()
