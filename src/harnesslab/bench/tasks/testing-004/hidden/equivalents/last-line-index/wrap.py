"""Text wrapping."""


def wrap_text(text, width):
    """Wrap text, treating the last element of the result as the open line."""
    if width < 1:
        raise ValueError("width must be at least 1")
    lines = []
    for word in text.split():
        pieces = [word[i : i + width] for i in range(0, len(word), width)]
        for piece in pieces[:-1]:
            lines.append(piece)
        word = pieces[-1]
        if lines and len(lines[-1]) < width and len(lines[-1]) + 1 + len(word) <= width:
            lines[-1] += " " + word
        else:
            lines.append(word)
    return lines
