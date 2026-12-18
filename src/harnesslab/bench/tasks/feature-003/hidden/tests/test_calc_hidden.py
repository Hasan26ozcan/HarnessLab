import unittest

from calc import evaluate


class HiddenValueTests(unittest.TestCase):
    def test_precedence(self):
        self.assertEqual(evaluate("2 + 3 * 4"), 14)
        self.assertEqual(evaluate("2 * 3 + 4 * 5"), 26)
        self.assertEqual(evaluate("20 - 6 / 3"), 18.0)

    def test_parentheses(self):
        self.assertEqual(evaluate("(2 + 3) * 4"), 20)
        self.assertEqual(evaluate("((1 + 2) * (3 + 4))"), 21)
        self.assertEqual(evaluate("(((7)))"), 7)

    def test_equal_precedence_is_left_to_right(self):
        self.assertEqual(evaluate("10 - 4 - 3"), 3)
        self.assertEqual(evaluate("100 / 10 / 5"), 2.0)
        self.assertEqual(evaluate("8 / 4 * 2"), 4.0)
        self.assertEqual(evaluate("2 * 3 / 4"), 1.5)

    def test_unary_minus(self):
        self.assertEqual(evaluate("-3"), -3)
        self.assertEqual(evaluate("- 3"), -3)
        self.assertEqual(evaluate("2 * -3"), -6)
        self.assertEqual(evaluate("2 - -3"), 5)
        self.assertEqual(evaluate("--3"), 3)
        self.assertEqual(evaluate("-(2 + 3)"), -5)
        self.assertEqual(evaluate("-2 * 3"), -6)

    def test_whitespace_is_ignored(self):
        self.assertEqual(evaluate("  1+2  "), 3)
        self.assertEqual(evaluate("\t3 *\n4"), 12)
        self.assertEqual(evaluate("1+2*3"), 7)

    def test_decimals(self):
        self.assertAlmostEqual(evaluate("0.1 + 0.2"), 0.3)
        self.assertEqual(evaluate("2.5 * 4"), 10.0)
        self.assertEqual(evaluate("10 / 4"), 2.5)

    def test_result_types(self):
        self.assertIsInstance(evaluate("2 * 3"), int)
        self.assertIsInstance(evaluate("2 + 3"), int)
        self.assertIsInstance(evaluate("4 / 2"), float)
        self.assertIsInstance(evaluate("1.5 + 1.5"), float)


class HiddenErrorTests(unittest.TestCase):
    def assert_invalid(self, expression):
        with self.assertRaises(ValueError, msg=repr(expression)):
            evaluate(expression)

    def test_empty(self):
        for expression in ["", "   ", "\n"]:
            self.assert_invalid(expression)

    def test_missing_operands(self):
        for expression in ["2 +", "* 3", "()", "2 * * 3", "(+)", "-"]:
            self.assert_invalid(expression)

    def test_missing_operators(self):
        for expression in ["2 3", "2 (3)", "(1)(2)", "1 2 + 3"]:
            self.assert_invalid(expression)

    def test_unbalanced_parentheses(self):
        for expression in ["(2", "2)", "((1 + 2)", "(1 + 2))", ")("]:
            self.assert_invalid(expression)

    def test_unknown_characters_and_names(self):
        for expression in ["2 $ 3", "abc", "1 + abs(-2)", "2 ** 3", "2 // 3", "1_000", "4 % 3"]:
            self.assert_invalid(expression)

    def test_malformed_numbers(self):
        for expression in ["1.2.3", ".5", "5.", "1..2"]:
            self.assert_invalid(expression)

    def test_unary_plus_is_not_supported(self):
        self.assert_invalid("+3")
        self.assert_invalid("2 * +3")


class HiddenDivisionTests(unittest.TestCase):
    def test_division_by_zero(self):
        for expression in ["1 / 0", "1 / (2 - 2)", "5 / 0.0"]:
            with self.assertRaises(ZeroDivisionError, msg=expression):
                evaluate(expression)


if __name__ == "__main__":
    unittest.main()
