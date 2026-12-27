"""Resolve short endings from original election labels, before spelling comparison."""

import re
import unicodedata
from collections import defaultdict

from local_elections.common.council_linkage import (
    canonical_sections,
    protected_letters,
    section_key,
    spell_sections,
)
from local_elections.common.council_qualifiers import base_words, word_edits

# A terminal I may be an initial. Only I and II together license a series.
_TERMINAL = re.compile(r"([^()]+?)(?:[-.\s]+([^-\s().]+)|\s*\(([^()]+)\))\.?$")
_SERIES = {"i": "1", "ii": "2", "iii": "3", "iv": "4"}


def _fold(value):
    return " ".join(value.casefold().split())


def expand_elections(labels, rules):
    """Use only printed forms from the same state, district, block and stem.

    A numbered series must coexist within one election. Full spellings can
    come from other years. Never feed an inferred word back as evidence.
    """
    aliases = {}
    for row in rules.itertuples():
        key = row.state, _fold(row.abbreviation)
        if key in aliases or not row.reference.strip():
            raise ValueError(f"Duplicate or unsupported abbreviation: {key}")
        forms = {_fold(form) for form in row.full_forms.split("|")}
        if not key[1] or "" in forms or key[1] in forms:
            raise ValueError(f"Invalid full form: {key}")
        aliases[key] = forms

    if not labels.label_id.is_unique or labels.label_id.isna().any():
        raise ValueError("Expected one row per label")
    out = labels.set_index("label_id").copy()
    out["expanded_name"] = out.gram_panchayat
    out["rule"] = "as_printed"
    out["support_id"] = ""
    out["support_year"] = ""
    series = defaultdict(dict)
    words = defaultdict(dict)
    candidates = []
    full = {word for forms in aliases.values() for word in forms}
    for row in out.itertuples():
        name = row.gram_panchayat.strip()
        match = _TERMINAL.fullmatch(name)
        if not match:
            continue
        base, word, bracket = match.groups()
        stem = base.strip()
        if not any(c.isalpha() for c in stem):
            continue
        suffix = _fold(word or bracket).rstrip(".").replace("०", "0")
        if suffix.isdecimal():
            suffix = str(int(suffix))
        if not row.block.strip() or not row.district.strip():
            if (row.state, suffix) in aliases:
                out.at[row.Index, "rule"] = "unconfirmed"
            continue
        group = row.state, _fold(row.district), _fold(row.block), _fold(stem)
        period = group, row.year, row.election_type
        if suffix in full:
            words[group].setdefault(suffix, (row.Index, word or bracket))
        if len(suffix) == 1 or suffix in _SERIES:
            series[period].setdefault(suffix, row.Index)
        if suffix in _SERIES or (row.state, suffix) in aliases:
            candidates.append((row.Index, stem, suffix, group, period))

    for idx, stem, suffix, group, period in candidates:
        if suffix in _SERIES:
            forms = series[period]
            one = forms.get("i") or forms.get("1")
            two = forms.get("ii") or forms.get("2")
            if not (one and two) or forms.keys() - _SERIES.keys() - set(
                _SERIES.values()
            ):
                continue
            witness = two if suffix == "i" else one
            expansion = _SERIES[suffix]
            rule = "roman_series"
        else:
            permitted = aliases[group[0], suffix]
            matches = words[group].keys() & permitted
            if len(matches) != 1:
                out.at[idx, "rule"] = "unconfirmed"
                continue
            witness, expansion = words[group][matches.pop()]
            rule = "printed_in_block"
        out.at[idx, "expanded_name"] = stem + " " + expansion
        out.at[idx, "rule"] = rule
        out.at[idx, "support_id"] = witness
        out.at[idx, "support_year"] = str(out.at[witness, "year"])

    out["section_key"] = out.expanded_name.map(section_key)
    decimal = out.expanded_name.str.contains(r"\d") & out.rule.eq("as_printed")
    numbered = decimal | out.rule.eq("roman_series")
    out.loc[numbered, "expanded_name"] = out.loc[numbered, "expanded_name"].map(
        spell_sections
    )
    out.loc[decimal & out.expanded_name.ne(out.gram_panchayat), "rule"] = (
        "decimal_section"
    )
    out["support_name"] = out.support_id.map(out.gram_panchayat).fillna("")
    # A changed name can coalesce two printed labels. Flag both for review.
    scope = ["state", "district", "block", "year", "election_type"]
    keys = out[scope].apply(lambda col: col.astype(str).str.casefold().str.strip())
    keys["name"] = out.expanded_name.map(
        lambda x: " ".join(base_words(canonical_sections(x)))
    )
    changed = out.expanded_name.ne(out.gram_panchayat)
    affected = keys[changed & keys.duplicated(keep=False)]
    out["collision"] = False
    if not affected.empty:
        collided = keys.reset_index().merge(affected.drop_duplicates(), on=list(keys))
        out.loc[collided.label_id, "collision"] = True
    return out.reset_index()


def compare_labels(left, right, *, keys=None):
    """Check spelling only, independently of any claim about council identity."""
    if not left or not right:
        return "missing"
    if left.isascii() != right.isascii() and any(
        c.isalpha() and not c.isascii() for c in left + right
    ):
        return "different_scripts"
    a, b = (canonical_sections(x) for x in (left, right))
    if keys is None:
        keys = section_key(a), section_key(b)
    if keys[0] != keys[1]:
        return "number_review"
    if protected_letters(a) != protected_letters(b):
        return "marker_review"
    edits = word_edits(base_words(a), base_words(b), min_length=5)
    return {0: "same", 1: "one_edit", None: "other"}[edits]


def direction_parts(name, directions):
    """Keep the stem intact and tag one printed compass word at either edge."""
    text = _fold(unicodedata.normalize("NFC", name))
    if text.count(",") > 1 or any(c in text for c in "()/;+"):
        return None
    if "," in text:
        head, tail = map(str.strip, text.split(","))
    else:
        head, _, tail = text.partition(" ")
        if head not in directions:
            head, _, tail = text.rpartition(" ")
    if not head or not tail:
        return None
    if head in directions:
        stem, direction, position = tail, head, "first"
    elif tail in directions:
        stem, direction, position = head, tail, "last"
    else:
        return None
    words = base_words(stem)
    if directions.intersection(words) or not any(c.isalpha() for c in stem):
        return None
    return stem, direction, position
