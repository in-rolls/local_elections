"""Read section numbers, letters and words from council labels.

Linking itself is done by https://github.com/in-rolls/gp_match.
"""

import re
import unicodedata

# A fixed vocabulary keeps the readable forms and supported Roman range aligned.
_SECTIONS = [
    ("I", "One"),
    ("II", "Two"),
    ("III", "Three"),
    ("IV", "Four"),
    ("V", "Five"),
    ("VI", "Six"),
    ("VII", "Seven"),
    ("VIII", "Eight"),
    ("IX", "Nine"),
    ("X", "Ten"),
    ("XI", "Eleven"),
    ("XII", "Twelve"),
    ("XIII", "Thirteen"),
    ("XIV", "Fourteen"),
    ("XV", "Fifteen"),
    ("XVI", "Sixteen"),
    ("XVII", "Seventeen"),
    ("XVIII", "Eighteen"),
    ("XIX", "Nineteen"),
    ("XX", "Twenty"),
]
_ROMAN = {label: i for i, (label, _) in enumerate(_SECTIONS, 1)}
_CARDINAL = {i: word for i, (_, word) in enumerate(_SECTIONS, 1)}
_END_NUMBER = re.compile(r"(?:[-.\s]+(\d+)|\s*\((\d+)\))\.?$")
_PART = re.compile(r"\d+|(?<!\w)(?:[ivxIVX]+|[A-Za-z])(?!\w)")


def _parts(label):
    for match in _PART.finditer(unicodedata.normalize("NFKC", label)):
        token = match.group().upper()
        if token.isdecimal() or len(token) == 1 or token in _ROMAN:
            yield token


def section_numbers(label, *, roman):
    """Read decimal digits and, where attested, standalone Roman I–XX."""
    return tuple(
        int(token) if token.isdecimal() else _ROMAN[token]
        for token in _parts(label)
        if token.isdecimal() or (roman and token in _ROMAN)
    )


def canonical_sections(label, *, roman=False):
    """Standardize numeral spellings without expanding unverified initials."""

    def replace(match):
        token = match.group().upper()
        if token.isdecimal():
            return str(int(token))
        if roman and token in _ROMAN:
            return str(_ROMAN[token])
        return match.group()

    return _PART.sub(replace, unicodedata.normalize("NFKC", label))


def section_key(label, *, roman=False):
    """Keep all numbers in order, even when the display spells out just one."""
    return "|".join(map(str, section_numbers(label, roman=roman)))


def spell_sections(label, *, roman=False):
    """Spell terminal section numbers and independently confirmed Roman tokens."""
    # Leading serials and embedded digits may be part of a code.
    text = canonical_sections(label, roman=True) if roman else label
    match = _END_NUMBER.search(text)
    if match:
        word = _CARDINAL.get(int(match[1] or match[2]))
        stem = text[: match.start()].strip()
        if word and any(c.isalpha() for c in stem) and not stem[-1].isdigit():
            return stem + " " + word
    if roman:
        # An attested section can occur inside the name, e.g. Perambur II Sethi.
        def replace(match):
            value = _ROMAN.get(match.group().upper())
            return _CARDINAL[value] if value else match.group()

        return _PART.sub(replace, unicodedata.normalize("NFKC", label))
    return label


def base_words(value):
    # Preserve vowel signs in the comparison, without counting them as letters.
    text = unicodedata.normalize("NFC", value.casefold())
    text = text.replace("\u200c", "").replace("\u200d", "")
    return tuple(
        "".join(
            c if c.isalnum() or unicodedata.category(c).startswith("M") else " "
            for c in text
        ).split()
    )


def word_edits(left, right, *, min_length):
    """Return 0 or 1 edits in aligned words, or None for a withheld pair."""
    from rapidfuzz.distance import Levenshtein

    if not left or len(left) != len(right):
        return None
    changes = [(a, b) for a, b in zip(left, right, strict=True) if a != b]
    if not changes:
        return 0
    if len(changes) > 1:
        return None
    a, b = changes[0]
    if min(sum(c.isalpha() for c in word) for word in (a, b)) < min_length:
        return None
    return 1 if Levenshtein.distance(a, b, score_cutoff=1) == 1 else None


def protected_letters(label):
    """Protect standalone letters and unexpanded Roman-looking labels."""
    letters = tuple(t for t in _parts(label) if not t.isdecimal())
    # A longer unexpanded parenthetical can distinguish two councils too.
    raw = (part.strip().upper() for part in re.findall(r"\(([^()]*)\)", label))
    return letters + tuple(
        p for p in raw if len(p) > 1 and not p.isdecimal() and p not in _ROMAN
    )
