"""Keep distinguishing information that a state's spelling key can erase.

Apply these checks to pairs selected within a reviewed block. A rejected
pair stays unresolved. Removing it and matching again could promote a rival.
"""

import re
import unicodedata

import pandas as pd

_ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"]
_PART = re.compile(r"\d+|(?<!\w)(?:VIII|VII|III|VI|IV|IX|II|X|V|I)(?!\w)")


def section_numbers(label, *, roman):
    """Read decimal digits in any script and optionally standalone Roman I–X.

    The input is the place label after removing report serial numbers.
    States decide whether a lone Roman token can denote a section.
    """
    label = unicodedata.normalize("NFC", label).upper()
    return tuple(
        int(token) if token.isdecimal() else _ROMAN.index(token) + 1
        for token in _PART.findall(label)
        if roman or token.isdecimal()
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
            decision=pd.Series(dtype=str),
        )
    review = pd.Series(False, index=result.index)
    conflict = review.copy()
    for side in ("left", "right"):
        index = result[f"{side}_index"]
        if index.isna().any() or not index.is_unique:
            raise ValueError("Expected one proposal per council on each side")
        for field in ("block", "name"):
            values = result[f"{field}_{side}"]
            if values.isna().any() or values.astype(str).str.strip().eq("").any():
                raise ValueError(f"Missing {field} on the {side}")
        # Arrow list arrays can report equal numeric sequences as unequal.
        result[f"numbers_{side}"] = pd.Series(
            [section_numbers(name, roman=roman) for name in result[f"name_{side}"]],
            index=result.index,
            dtype=object,
        )
    if not result.block_left.eq(result.block_right).all():
        raise ValueError("Proposal crosses the reviewed block mapping")
    for field in ("qualifier", "numbers"):
        left = result[f"{field}_left"]
        right = result[f"{field}_right"]
        both = left.map(_present).astype(bool) & right.map(_present).astype(bool)
        different = left.ne(right).fillna(False)
        review |= (different & ~both) | left.isna() | right.isna()
        conflict |= both & different
    result["decision"] = "candidate"
    result.loc[review, "decision"] = "review"
    result.loc[conflict, "decision"] = "conflict"
    return result


def _present(value):
    """A number tuple or a canonical qualifier must be nonempty."""
    return bool(value) if isinstance(value, (tuple, str)) else False


def propose_councils(left, right, *, comparisons, min_score, margin, roman=False):
    """Compare unresolved councils within reviewed blocks using optional preclink.

    Each index is a unique council ID within one source and snapshot. Retain
    unmatched inputs separately. Pass explicit state-specific scoring rules.
    """
    from preclink import Pipeline

    for frame in (left, right):
        if frame.index.hasnans or not frame.index.is_unique:
            raise ValueError("Supply one row per known council ID")
        for field in ("block", "name"):
            if (
                frame[field].isna().any()
                or frame[field].astype(str).str.strip().eq("").any()
            ):
                raise ValueError(f"Missing {field} in council input")
        if "qualifier" not in frame:
            raise ValueError("Supply the state qualifier column")
    if not (0 < min_score <= 1 and 0 < margin <= 1):
        raise ValueError("Require a positive score and margin no greater than one")
    # Mutual unique winners already form a one-to-one assignment.
    result = (
        Pipeline()
        .block(on="block")
        .score(comparisons)
        .filter(min_score=min_score, margin=margin, reciprocal=True)
        .decide(method="greedy")
        .build()
        .link(left, right)
    )
    return check_council_pairs(result.matches, roman=roman)
