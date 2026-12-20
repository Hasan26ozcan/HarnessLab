import unittest

from query import parse_query_string


class MostBehaviorTest(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(parse_query_string(""), {})

    def test_pairs_and_order(self):
        self.assertEqual(list(parse_query_string("b=1&a=2")), ["b", "a"])

    def test_leading_question_mark(self):
        self.assertEqual(parse_query_string("?a=1"), {"a": ["1"]})

    def test_repeated_keys(self):
        self.assertEqual(parse_query_string("a=1&a=2"), {"a": ["1", "2"]})

    def test_pair_without_equals(self):
        self.assertEqual(parse_query_string("flag&x=1"), {"flag": [""], "x": ["1"]})

    def test_first_equals_splits(self):
        self.assertEqual(parse_query_string("a=b=c"), {"a": ["b=c"]})

    def test_empty_pairs_and_keys(self):
        self.assertEqual(parse_query_string("a=1&&=x"), {"a": ["1"]})

    def test_plus_and_escapes(self):
        self.assertEqual(parse_query_string("q=a+b%26c"), {"q": ["a b&c"]})

    def test_escaped_plus(self):
        self.assertEqual(parse_query_string("q=1%2B1"), {"q": ["1+1"]})
