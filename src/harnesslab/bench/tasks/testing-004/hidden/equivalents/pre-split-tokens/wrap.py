"""Text wrapping."""


def wrap_text(text, width):
    """Wrap text by first cutting long words into tokens, then packing tokens greedily."""
    if width < 1:
        raise ValueError("width must be at least 1")
    tokens = []
    for word in text.split():
        while len(word) > width:
            tokens.append(word[:width])
            word = word[width:]
        tokens.append(word)
    lines = []
    for token in tokens:
        if lines and len(lines[-1]) + 1 + len(token) <= width:
            lines[-1] = lines[-1] + " " + token
        else:
            lines.append(token)
    return lines
