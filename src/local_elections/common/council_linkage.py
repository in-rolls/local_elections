"""Keep distinguishing information that a state's spelling key can erase.

Apply these checks to pairs selected within a reviewed block. A rejected
pair stays unresolved. Removing it and matching again could promote a rival.
"""

import re
import unicodedata

import pandas as pd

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


def _section_keys(frame, side="", *, roman=False):
    key = "section_key" + side
    if key in frame:
        return frame[key].fillna("").astype(str)
    return frame["name" + side].map(lambda label: section_key(label, roman=roman))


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


def check_council_pairs(pairs, *, roman=False):
    """Check one-to-one proposals with preclink's left/right column suffixes.

    Pass the original label in name, a reviewed geographic group in block
    and state-standardized distinguishing words in qualifier. Use an empty
    string for an unqualified label. Null means the field is unknown.
    """
    result = pairs.copy()
    if result.empty:
        return result.assign(
            numbers_left=pd.Series(dtype=object),
            numbers_right=pd.Series(dtype=object),
            letters_left=pd.Series(dtype=object),
            letters_right=pd.Series(dtype=object),
            decision=pd.Series(dtype=str),
        )
    review = pd.Series(False, index=result.index)
    conflict = review.copy()
    words = {}
    for side in ("left", "right"):
        index = result[f"{side}_index"]
        if index.isna().any() or not index.is_unique:
            raise ValueError("Expected one proposal per council on each side")
        for field in ("block", "name"):
            values = result[f"{field}_{side}"]
            if values.isna().any() or values.astype(str).str.strip().eq("").any():
                raise ValueError(f"Missing {field} on the {side}")
        labels = result.get(f"expanded_name_{side}", result[f"name_{side}"])
        labels = labels.map(lambda s: canonical_sections(s, roman=roman))
        words[side] = labels.map(base_words)
        result[f"letters_{side}"] = pd.Series(
            [protected_letters(x) for x in labels], index=result.index, dtype=object
        )
        sections = _section_keys(result, "_" + side, roman=roman)
        local_key = f"local_section_key_{side}"
        if local_key in result:
            local = result[local_key].fillna("").astype(str)
            conflict |= sections.ne("") & local.ne("") & sections.ne(local)
            sections = sections.where(sections.ne(""), local)
        # Arrow list arrays can report equal numeric sequences as unequal.
        result[f"numbers_{side}"] = pd.Series(
            [tuple(map(int, value.split("|"))) if value else () for value in sections],
            index=result.index,
            dtype=object,
        )
    if not result.block_left.eq(result.block_right).all():
        raise ValueError("Proposal crosses the reviewed block mapping")
    for field in ("qualifier", "numbers", "letters"):
        left = result[f"{field}_left"]
        right = result[f"{field}_right"]
        both = left.map(_present).astype(bool) & right.map(_present).astype(bool)
        different = left.ne(right).fillna(False)
        review |= (different & ~both) | left.isna() | right.isna()
        conflict |= both & different
    # A whole-name score can hide a change in a short, distinguishing word.
    # Check the selected pair only, so a rejection cannot promote its rival.
    review |= pd.Series(
        [
            word_edits(a, b, min_length=5) is None
            for a, b in zip(words["left"], words["right"], strict=True)
        ],
        index=result.index,
    )
    result["decision"] = "candidate"
    result.loc[review, "decision"] = "review"
    result.loc[conflict, "decision"] = "conflict"
    return result


def _present(value):
    """A number tuple or a canonical qualifier must be nonempty."""
    return bool(value) if isinstance(value, (tuple, str)) else False


def propose_councils(
    left,
    right,
    *,
    comparisons,
    min_score,
    margin,
    roman=False,
    spelling_key=str.casefold,
):
    """Compare unresolved councils within reviewed blocks using optional preclink.

    Each index is a unique council ID within one source and snapshot. Retain
    unmatched inputs separately. Pass explicit state-specific scoring rules.
    """
    from preclink import Pipeline

    def prepare(frame):
        if "name" not in frame and "english" in frame:
            frame = frame.rename(columns={"english": "name"})
        if frame.index.hasnans or not frame.index.is_unique:
            raise ValueError("Supply one row per known council ID")
        for field in ("block", "name", "expanded_name"):
            if (
                frame[field].isna().any()
                or frame[field].astype(str).str.strip().eq("").any()
            ):
                raise ValueError(f"Missing {field} in council input")
        if "qualifier" not in frame:
            raise ValueError("Supply the state qualifier column")
        if "status" in frame:
            frame = frame[
                frame.status.isin(["literal", "confirmed", "number", "unchanged"])
            ]
        names = frame.expanded_name.map(lambda s: canonical_sections(s, roman=roman))
        return frame.assign(
            key=names.map(spelling_key),
            sections=_section_keys(frame, roman=roman),
            letters=[protected_letters(s) for s in names],
        )

    if not (0 < min_score <= 1 and 0 < margin <= 1):
        raise ValueError("Require a positive score and margin no greater than one")
    # Mutual unique winners already form a one-to-one assignment.
    result = (
        Pipeline()
        .block(on=["block", "sections", "letters", "qualifier"])
        .score(comparisons)
        .filter(min_score=min_score, margin=margin, reciprocal=True)
        .decide(method="greedy")
        .build()
        .link(prepare(left), prepare(right))
    )
    return check_council_pairs(result.matches, roman=roman)
