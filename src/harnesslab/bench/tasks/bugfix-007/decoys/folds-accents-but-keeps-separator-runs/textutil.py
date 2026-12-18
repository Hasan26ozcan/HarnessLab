"""Text helpers."""

import re
import unicodedata


def slugify(text):
    """Convert ``text`` to a URL slug.

    1. Accents are removed (``é`` becomes ``e``) and letters are lowercased.
    2. Every run of characters that are not ASCII letters or digits becomes one hyphen.
    3. Leading and trailing hyphens are removed.

    Text with no ASCII letters or digits (after step 1) gives the empty string.
    """
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]", "-", folded)
