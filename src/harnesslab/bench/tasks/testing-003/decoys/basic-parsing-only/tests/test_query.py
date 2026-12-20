import unittest

from query import parse_query_string


class BasicParsingTest(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(parse_query_string(""), {})

    def test_single_pair(self):
        self.assertEqual(parse_query_string("a=1"), {"a": ["1"]})

    def test_two_pairs(self):
        self.assertEqual(parse_query_string("a=1&b=2"), {"a": ["1"], "b": ["2"]})

    def test_leading_question_mark(self):
        self.assertEqual(parse_query_string("?a=1"), {"a": ["1"]})

    def test_pair_without_equals(self):
        self.assertEqual(parse_query_string("flag"), {"flag": [""]})
