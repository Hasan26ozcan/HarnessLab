import unittest

from textutil import slugify


class VisibleTests(unittest.TestCase):
    def test_simple_phrase(self):
        self.assertEqual(slugify("Hello World"), "hello-world")

    def test_already_a_slug(self):
        self.assertEqual(slugify("already-a-slug"), "already-a-slug")


if __name__ == "__main__":
    unittest.main()
