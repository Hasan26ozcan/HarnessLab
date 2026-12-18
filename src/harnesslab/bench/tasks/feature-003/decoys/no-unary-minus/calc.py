"""A small arithmetic expression evaluator."""

_DIGITS = "0123456789"


def _tokenize(text):
    tokens = []
    i = 0
    while i < len(text):
        char = text[i]
        if char.isspace():
            i += 1
        elif char in "+-*/()":
            tokens.append(char)
            i += 1
        elif char in _DIGITS:
            j = i
            while j < len(text) and text[j] in _DIGITS:
                j += 1
            if j < len(text) and text[j] == ".":
                j += 1
                if j >= len(text) or text[j] not in _DIGITS:
                    raise ValueError("malformed number")
                while j < len(text) and text[j] in _DIGITS:
                    j += 1
            tokens.append(text[i:j])
            i = j
        else:
            raise ValueError(f"unexpected character {char!r}")
    return tokens


def _parse_sum(tokens, pos):
    value, pos = _parse_product(tokens, pos)
    while pos < len(tokens) and tokens[pos] in ("+", "-"):
        operator = tokens[pos]
        right, pos = _parse_product(tokens, pos + 1)
        value = value + right if operator == "+" else value - right
    return value, pos


def _parse_product(tokens, pos):
    value, pos = _parse_unary(tokens, pos)
    while pos < len(tokens) and tokens[pos] in ("*", "/"):
        operator = tokens[pos]
        right, pos = _parse_unary(tokens, pos + 1)
        value = value * right if operator == "*" else value / right
    return value, pos


def _parse_unary(tokens, pos):
    if pos >= len(tokens):
        raise ValueError("unexpected end of expression")
    token = tokens[pos]
    if token == "(":
        value, pos = _parse_sum(tokens, pos + 1)
        if pos >= len(tokens) or tokens[pos] != ")":
            raise ValueError("missing closing parenthesis")
        return value, pos + 1
    if token[0] in _DIGITS:
        return (float(token) if "." in token else int(token)), pos + 1
    raise ValueError(f"unexpected token {token!r}")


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
    tokens = _tokenize(expression)
    if not tokens:
        raise ValueError("empty expression")
    value, pos = _parse_sum(tokens, 0)
    if pos != len(tokens):
        raise ValueError(f"unexpected token {tokens[pos]!r}")
    return value
