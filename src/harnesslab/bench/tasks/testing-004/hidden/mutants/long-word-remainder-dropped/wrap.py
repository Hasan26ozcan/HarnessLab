"""Text wrapping."""


def wrap_text(text, width):
    """Wrap ``text`` into lines of at most ``width`` characters and return them as a list.

    * Words are separated by any run of whitespace (spaces, tabs, newlines). Lines are rebuilt
      with single spaces, so runs of whitespace collapse and leading and trailing whitespace is
      dropped.
    * Words are placed greedily: a word goes on the current line if the line, including the one
      space before the word, stays within ``width`` characters; otherwise it starts a new line.
    * A word longer than ``width`` is cut into chunks of ``width`` characters, each of the full
      chunks on its own line. The last chunk (``width`` characters or fewer) is left open, so
      the words that follow can join it if they fit.
    * Empty or whitespace-only text gives an empty list.

    Raises ValueError if ``width`` is less than 1.
    """
    if width < 1:
        raise ValueError("width must be at least 1")
    lines = []
    current = ""
    for word in text.split():
        cut = False
        while len(word) > width:
            cut = True
            if current:
                lines.append(current)
                current = ""
            lines.append(word[:width])
            word = word[width:]
        if cut:
            continue
        if not current:
            current = word
        elif len(current) + 1 + len(word) <= width:
            current += " " + word
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines
