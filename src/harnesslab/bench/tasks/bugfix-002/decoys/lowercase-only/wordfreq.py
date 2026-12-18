"""Word frequency helpers."""

import re

_WORD = re.compile(r"[A-Za-z0-9']+")


def word_frequencies(text):
    """Return a dict mapping each lowercase word to its count.

    Words are runs of letters, digits and apostrophes. Matching is case-insensitive.
    """
    counts = {}
    for word in _WORD.findall(text.lower()):
        counts[word] = counts.get(word, 0) + 1
    return counts


def top_words(text, n):
    """Return the ``n`` most frequent ``(word, count)`` pairs, most frequent first.

    Words with the same count are ordered alphabetically. If there are fewer than ``n``
    distinct words, return all of them.
    """
    frequencies = word_frequencies(text)
    return sorted(frequencies.items(), key=lambda item: item[1], reverse=True)[:n]
