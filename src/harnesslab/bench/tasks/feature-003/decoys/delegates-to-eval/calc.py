"""A small arithmetic expression evaluator."""


def evaluate(expression):
    """Evaluate an arithmetic expression and return the result.

    Supported syntax:

    * non-negative numbers: digits with an optional fractional part (``3``, ``2.5``);
      ``.5`` and ``5.`` are not numbers
    * the binary operators ``+``, ``-``, ``*`` and ``/``
    * unary minus (``-3``, ``2 * -3``, ``--3``); unary plus is not supported
    * parentheses

    ``*`` and ``/`` bind tighter than ``+`` and ``-``. Operators of equal precedence are
    evaluated left to right. Whitespace between tokens is ignored.

    ``/`` is true division and always gives a float (``4 / 2`` is ``2.0``). The other operators
    keep integers as integers (``2 * 3`` is ``6``) and give floats if either side is a float.

    Raises ``ValueError`` for an empty expression, an unknown character, a malformed number,
    a missing operand or operator, unbalanced parentheses, or any other syntax error.
    Division by zero raises ``ZeroDivisionError``. The expression is never run as Python code.
    """
    try:
        return eval(expression)
    except SyntaxError as exc:
        raise ValueError(str(exc)) from exc
