"""Query string parsing."""

HEX = b"0123456789abcdefABCDEF"


def _decode(text):
    raw = text.replace("+", " ").encode("utf-8")
    out = bytearray()
    i = 0
    while i < len(raw):
        digits = raw[i + 1 : i + 3]
        if raw[i : i + 1] == b"%" and len(digits) == 2 and all(d in HEX for d in digits):
            out.append(int(digits, 16))
            i += 3
        else:
            out.append(raw[i])
            i += 1
    return bytes(out).decode("utf-8", errors="replace")


def parse_query_string(query):
    """Parse a URL query string into a dict that maps each key to a list of its values.

    * A single leading "?" is ignored.
    * Pairs are separated by "&". Empty pairs are skipped, so "a=1&&b=2" has two pairs.
    * A pair is split at its first "=": "a=b=c" has the key "a" and the value "b=c".
    * A pair without "=" has the empty string as its value: "flag" gives {"flag": [""]}.
    * A pair with an empty key (such as "=x") is skipped.
    * "+" means a space. "%XX" (two hexadecimal digits, either case) is the escape for one byte;
      the bytes are decoded as UTF-8 after "+" has been turned into a space, so "%2B" is a literal
      "+". A "%" that does not start a valid escape is kept as it is ("100%", "%zz"). Bytes that
      are not valid UTF-8 become U+FFFD. Keys are decoded the same way as values.
    * A key that appears several times collects its values in order: "a=1&a=2" gives
      {"a": ["1", "2"]}. Keys are in the order in which they first appear.
    """
    if query.startswith("?"):
        query = query[1:]
    result = {}
    for part in query.split("&"):
        if not part:
            continue
        key, _, value = part.partition("=")
        if not key:
            continue
        result.setdefault(_decode(key), []).append(_decode(value))
    return result
