import unittest

from interval import merge_intervals


class HappyPathTest(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(merge_intervals([]), [])

    def test_single(self):
        self.assertEqual(merge_intervals([(1, 2)]), [(1, 2)])

    def test_disjoint(self):
        self.assertEqual(merge_intervals([(1, 2), (4, 5)]), [(1, 2), (4, 5)])

    def test_overlap(self):
        self.assertEqual(merge_intervals([(1, 5), (3, 8)]), [(1, 8)])

    def test_chain_of_overlaps(self):
        self.assertEqual(merge_intervals([(1, 3), (2, 5), (4, 6)]), [(1, 6)])
