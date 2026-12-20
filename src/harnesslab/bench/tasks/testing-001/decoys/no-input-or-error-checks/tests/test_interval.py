import unittest

from interval import merge_intervals


class MergeTest(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(merge_intervals([]), [])

    def test_disjoint(self):
        self.assertEqual(merge_intervals([(1, 2), (4, 5)]), [(1, 2), (4, 5)])

    def test_overlap(self):
        self.assertEqual(merge_intervals([(1, 5), (3, 8)]), [(1, 8)])

    def test_touching(self):
        self.assertEqual(merge_intervals([(1, 3), (3, 5)]), [(1, 5)])

    def test_nested(self):
        self.assertEqual(merge_intervals([(1, 10), (2, 3)]), [(1, 10)])

    def test_unsorted(self):
        self.assertEqual(merge_intervals([(5, 6), (1, 2), (3, 4)]), [(1, 2), (3, 4), (5, 6)])

    def test_chain(self):
        self.assertEqual(merge_intervals([(1, 2), (2, 3), (3, 4)]), [(1, 4)])
