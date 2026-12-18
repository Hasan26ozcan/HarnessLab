import unittest

from config import deep_merge
from loader import DEFAULTS, load_settings


class HiddenMergeTests(unittest.TestCase):
    def test_arguments_are_not_modified(self):
        base = {"a": {"x": 1}, "l": [1]}
        overrides = {"a": {"y": 2}, "l": [2, 3]}
        deep_merge(base, overrides)
        self.assertEqual(base, {"a": {"x": 1}, "l": [1]})
        self.assertEqual(overrides, {"a": {"y": 2}, "l": [2, 3]})

    def test_the_result_is_a_new_dict(self):
        base = {"a": 1}
        self.assertIsNot(deep_merge(base, {}), base)

    def test_non_dict_values_replace(self):
        self.assertEqual(deep_merge({"a": {"x": 1}}, {"a": 5}), {"a": 5})
        self.assertEqual(deep_merge({"a": 5}, {"a": {"x": 1}}), {"a": {"x": 1}})
        self.assertEqual(deep_merge({"l": [1, 2]}, {"l": [3]}), {"l": [3]})

    def test_result_shares_nothing_with_base(self):
        base = {"a": {"x": [1]}}
        result = deep_merge(base, {})
        result["a"]["x"].append(2)
        self.assertEqual(base, {"a": {"x": [1]}})

    def test_result_shares_nothing_with_overrides(self):
        overrides = {"a": {"x": [1]}, "l": [1]}
        result = deep_merge({}, overrides)
        result["a"]["x"].append(2)
        result["l"].append(2)
        self.assertEqual(overrides, {"a": {"x": [1]}, "l": [1]})

    def test_new_nested_keys_are_added(self):
        self.assertEqual(deep_merge({"a": 1}, {"b": {"c": 2}}), {"a": 1, "b": {"c": 2}})


class HiddenSettingsTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = {
            "server": dict(DEFAULTS["server"]),
            "features": list(DEFAULTS["features"]),
            "debug": DEFAULTS["debug"],
        }

    def test_defaults_are_unchanged_after_loading_with_overrides(self):
        load_settings({"server": {"port": 1}, "features": ["x"], "debug": True})
        self.assertEqual(DEFAULTS, self.snapshot)

    def test_calls_do_not_affect_each_other(self):
        load_settings({"server": {"port": 1}})
        self.assertEqual(load_settings()["server"]["port"], 8000)

    def test_returned_settings_can_be_changed_safely(self):
        first = load_settings()
        first["features"].append("admin")
        first["server"]["host"] = "example.org"
        self.assertEqual(load_settings()["features"], ["search"])
        self.assertEqual(load_settings()["server"]["host"], "localhost")
        self.assertEqual(DEFAULTS, self.snapshot)


if __name__ == "__main__":
    unittest.main()
