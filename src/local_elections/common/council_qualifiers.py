"""Read state-specific council suffixes before comparing spelling.

A name in a second column can repeat the English label. Require a local
script token and a distinct local base. Keep raw labels on every row.
"""

import re
import unicodedata

import pandas as pd

from local_elections.common.council_linkage import (
    canonical_sections,
    protected_letters,
    section_key,
    section_numbers,
    spell_sections,
)

# A parenthesis inside a joint name may qualify only one settlement.
_ENDING = re.compile(r"([^(),/;+]+?)(?:\s*\(([^()]+)\)|\s+([^\s()]+))\s*\.?$")


def _token(text):
    return unicodedata.normalize("NFC", text.strip().casefold().rstrip("."))


def _split(label):
    match = _ENDING.fullmatch(label.strip())
    if not match:
        return label, ""
    base, bracket, word = match.groups()
    return base.strip(), _token(bracket or word)


def _lookup(rules, field):
    result = {}
    for code, forms in zip(rules.code, rules[field], strict=True):
        for value in forms.split("|") if forms else []:
            key = _token(value)
            if not key or key in result:
                raise ValueError(f"Repeated or empty {field} form: {value}")
            result[key] = code
    return result


def parentheticals(frame):
    """Preserve repeated, embedded and malformed parentheses for manual review."""
    result = frame.copy()
    result["parenthetical"] = False
    for label in ("english", "local"):
        names = result[label].fillna("")
        result["parenthetical"] |= names.str.contains(r"[()]")
        result[label + "_parentheses"] = names.str.findall(r"\(([^()]*)\)").str.join(
            "|"
        )
    return result


def _parse(english, local, en, native, conditional):
    base, token = _split(english)
    local_base, other = _split(local)
    code = en.get(token, conditional.get(token))
    second = native.get(other)
    if token in conditional and code != second:
        status = "ambiguous"
    elif not (code or second):
        status = "unresolved"
    elif not (code and second):
        status = "one_script"
    elif code != second:
        status = "conflict"
    elif not any(c.isalpha() for c in base) or not any(
        c.isalpha() and not c.isascii() for c in local_base
    ):
        status = "missing_script"
    else:
        return base, local_base, code, "confirmed"
    return "", "", "", status


def parse_qualifiers(frame, rules):
    """Use one state's vocabulary on that state's two printed name fields."""
    columns = ["state_code", "code", "expansion", "english", "local", "evidence"]
    if (
        rules.empty
        or rules[columns].isna().any().any()
        or (
            rules[columns]
            .astype(str)
            .apply(lambda col: col.str.strip().eq(""))
            .any()
            .any()
        )
    ):
        raise ValueError("Incomplete qualifier rules")
    if rules.code.duplicated().any() or rules.state_code.nunique() != 1:
        raise ValueError("Use unique qualifier codes from one state")
    state = str(rules.state_code.iloc[0])
    if (
        frame.state_code.isna().any()
        or not frame.state_code.astype(str).eq(state).all()
    ):
        raise ValueError("State does not match qualifier vocabulary")
    en = _lookup(rules, "english")
    native = _lookup(rules, "local")
    conditional = _lookup(rules.fillna(""), "conditional")
    if en.keys() & conditional.keys() or any(key.isascii() for key in native):
        raise ValueError("Check ambiguous English forms and local script")
    out = parentheticals(frame)
    values = [
        _parse(a, b, en, native, conditional)
        for a, b in zip(out.english.fillna(""), out.local.fillna(""), strict=True)
    ]
    fields = ["base_en", "base_local", "qualifier", "status"]
    out[fields] = pd.DataFrame(values, index=out.index, columns=fields)
    out["expansion"] = out.qualifier.map(rules.set_index("code").expansion)
    return out


def expanded_names(parsed):
    """Materialize a source ID's expansion before computing any distances."""
    out = parsed.copy()
    approved = out.status.eq("confirmed")
    labels = out.english.where(~approved, out.base_en + " " + out.expansion.fillna(""))
    converted = []
    keys = []
    numeric = []
    for label, local in zip(labels, out.local.fillna(""), strict=True):
        numbers = section_numbers(label, roman=True)
        confirmed = numbers != section_numbers(
            label, roman=False
        ) and numbers == section_numbers(local, roman=False)
        numeric.append(confirmed)
        converted.append(spell_sections(label, roman=confirmed))
        keys.append(section_key(label, roman=confirmed))
    out["local_section_key"] = out.local.fillna("").map(section_key)
    out["expanded_local"] = out.local.fillna("").map(spell_sections)
    out["section_key"] = keys
    out["expanded_name"] = converted
    out["numeric_evidence"] = numeric
    return out


def name_table(frame, rules, *, reviewed=None):
    """Build one expansion row per source ID. Reviewed overrides are LGD only."""
    if not frame.id.is_unique or frame.id.isna().any():
        raise ValueError("Expected a unique ID for each council in one register")
    frame = frame.reset_index(drop=True)
    out = parentheticals(frame)
    for field in ["base_en", "base_local", "qualifier", "expansion"]:
        out[field] = ""
    out["status"] = "unresolved"
    for state, vocab in rules.groupby("state_code"):
        subset = frame[frame.state_code.astype(str).eq(str(state))]
        if not subset.empty:
            parsed = parse_qualifiers(subset, vocab)
            for field in ["base_en", "base_local", "qualifier", "expansion", "status"]:
                out.loc[subset.index, field] = parsed[field].fillna("")
    if reviewed is not None:
        checks = reviewed.rename(columns={"lgd_gp_code": "id"}).set_index("id")
        if not checks.index.is_unique:
            raise ValueError("Repeated reviewed LGD code")
        if not checks.index.isin(out.id).all():
            raise ValueError("An LGD expansion has no corresponding source ID")
        dated = out.id.isin(checks.index)
        anchors = checks.loc[out.loc[dated, "id"]].set_axis(out.index[dated])
        for col in ["english", "local"]:
            if not anchors[col].fillna("").eq(out.loc[dated, col].fillna("")).all():
                raise ValueError("Printed LGD name changed since the expansion review")
        out.loc[dated, "status"] = anchors.status
        out.loc[dated, "expansion"] = anchors.expansion.fillna("")
        individual = anchors.index[anchors.status.eq("local_and_village")]
        for field, label in (("base_en", "english"), ("base_local", "local")):
            out.loc[individual, field] = anchors.loc[individual, label].map(
                lambda text: _split(text)[0]
            )
        out.loc[individual, "qualifier"] = anchors.loc[
            individual, "expansion"
        ].str.casefold()
        out.loc[out.expansion.eq(""), "qualifier"] = ""
    out["evidence"] = out.status.replace({"confirmed": "state_rule"})
    out.loc[out.status.isin(["local_label", "local_and_village"]), "status"] = (
        "confirmed"
    )
    out = expanded_names(out)
    bare = out.status.eq("unresolved")
    tagged = out.english.str.contains(r"[()]") | out.english.map(
        lambda x: bool(protected_letters(x))
    )
    out.loc[bare & ~tagged, "status"] = "unchanged"
    out.loc[bare & tagged, "status"] = "literal"
    out.loc[bare, "evidence"] = "as_printed"
    out.loc[out.numeric_evidence & bare, "status"] = "number"
    out.loc[out.numeric_evidence & bare, "evidence"] = "local_digits"
    return out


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


def _without(words, position):
    return words[:position] + words[position + 1 :]


def _english_prefix(full, short):
    for i, (word, token) in enumerate(zip(full, short, strict=True)):
        if not word.startswith(token) or word == token or not word.isalpha():
            continue
        edits = word_edits(_without(full, i), _without(short, i), min_length=5)
        if edits is not None:
            yield i, edits


def _paired_prefix(full, short, position, edits):
    en, native = full
    abbr, local = short
    if len(en) != len(native) or len(en) != len(local):
        return None
    i = position
    word, token = en[i], abbr[i]
    if (
        len(word) < 4
        or len(token) > 4
        or not word.isascii()
        or section_numbers(token, roman=True)
    ):
        return None
    expanded, printed = native[i], local[i]
    if (
        not expanded.startswith(printed)
        or expanded == printed
        or not any(c.isalpha() and not c.isascii() for c in printed)
        or sum(c.isalpha() for c in expanded) < 2
    ):
        return None
    a, b = _without(native, i), _without(local, i)
    if any(char.isdecimal() for char in expanded):
        return None
    if any(
        x != y and any(c.isdecimal() for c in x + y)
        for x, y in zip(en + native, abbr + local, strict=True)
    ):
        return None
    if not any(sum(c.isalpha() for c in w) >= 4 for w in _without(en, i)):
        return None
    if not any(sum(c.isalpha() for c in w) >= 2 for w in a):
        return None
    other = word_edits(a, b, min_length=5)
    if other is None or (edits and other) or (len(token) == 1 and (edits or other)):
        return None
    return (i + 1, token, word, printed, expanded, edits, other)


def propose_abbreviations(left, right):
    """Propose local expansions using both printed scripts within reviewed blocks.

    Count exact and prefix rivals on English alone. A missing translation
    cannot make a competing expansion disappear. Never infer an ID here.
    """

    def index(frame):
        keys = ["state_code", "district", "block"]
        if (
            frame.id.isna().any()
            or not frame.id.is_unique
            or frame.id.astype(str).str.strip().eq("").any()
        ):
            raise ValueError("Expected one row per council")
        groups = {}
        for row in frame.dropna(subset=keys + ["english"]).itertuples():
            geo = (row.state_code, row.district, row.block)
            en = base_words(row.english)
            if len(en) < 2 or not all(str(k).strip() for k in geo):
                continue
            local = base_words(row.local) if pd.notna(row.local) else ()
            groups.setdefault((*geo, len(en)), []).append((row.id, (en, local)))
        return groups

    targets = index(right)
    pairs = []
    rivals = set()
    for key, rows in index(left).items():
        for i, x in rows:
            for j, y in targets.get(key, ()):
                if x[0] == y[0]:
                    rivals.add((i, j))
                    continue
                for side, full, short in (("left", x, y), ("right", y, x)):
                    for pos, edits in _english_prefix(full[0], short[0]):
                        rivals.add((i, j))
                        evidence = _paired_prefix(full, short, pos, edits)
                        if evidence:
                            pairs.append((i, j, side, *evidence))
    out = pd.DataFrame(
        pairs,
        columns=[
            "left_index",
            "right_index",
            "full_side",
            "position",
            "abbreviation",
            "expansion",
            "local_abbreviation",
            "local_expansion",
            "english_edits",
            "local_edits",
        ],
    )
    choices = pd.DataFrame(list(rivals), columns=["left_index", "right_index"])
    for side, other in [("left_index", "right_index"), ("right_index", "left_index")]:
        by_id = choices.groupby(side)[other].agg(
            lambda ids: "|".join(sorted(map(str, ids)))
        )
        out[side.replace("_index", "_choices")] = out[side].map(by_id)
    out["contested"] = out.left_choices.ne(
        out.right_index.astype(str)
    ) | out.right_choices.ne(out.left_index.astype(str))
    return out


def qualified_bases(parsed, *, roman=False, include_plain=False):
    """Keep confirmed bases and protect sections before choosing a nearest name."""
    confirmed = parsed.status.eq("confirmed")
    eligible = confirmed.copy()
    if include_plain:
        eligible |= parsed.status.isin(
            ["unchanged", "literal", "number"]
        ) & parsed.qualifier.eq("")
    out = parsed.loc[eligible].copy()
    if include_plain:
        plain = out.status.ne("confirmed")
        out.loc[plain, "base_local"] = out.loc[plain, "expanded_local"]
        # A literal stays literal. It can agree with another printed token,
        # never with a supplied interpretation of the same abbreviation.
        out.loc[plain, "qualifier"] = "as_printed"
        native = out.base_local.fillna("").map(
            lambda name: any(c.isalpha() and not c.isascii() for c in name)
        )
        out = out.loc[native.astype(bool)].copy()
    for suffix in ("en", "local"):
        base = out.expanded_name if suffix == "en" else out.base_local
        base = base.map(lambda text: canonical_sections(text, roman=roman))
        out["letters_" + suffix] = base.map(protected_letters)
        out["key_" + suffix] = base.map(base_words)
        out["numbers_" + suffix] = (
            out.section_key.fillna("")
            if suffix == "en"
            else base.map(lambda name: section_key(name, roman=roman))
        )
    return out


def propose_qualified(left, right, *, min_length, roman=False, include_plain=False):
    """Require an exact base in one script and at most one edit in the other.

    Set include_plain to compare unqualified names under the same safeguards.
    Each side has unique IDs and reviewed district and block keys. Retain
    every plausible rival and withhold all contested claims. Call separately
    for each comparable pair of snapshots. Never use missing names as keys.
    """
    if min_length < 1:
        raise ValueError("A positive minimum length is required")
    keys = [
        "state_code",
        "district",
        "block",
        "qualifier",
        "numbers_en",
        "numbers_local",
        "letters_en",
        "letters_local",
    ]
    scripts = ["key_en", "key_local"]

    def prepare(frame):
        if not frame.id.is_unique or frame.id.isna().any():
            raise ValueError("Require unique council IDs on each side")
        out = qualified_bases(frame, roman=roman, include_plain=include_plain)
        out = out.loc[
            out.key_en.map(bool).astype(bool) & out.key_local.map(bool).astype(bool)
        ]
        for column in [*keys[:4], *scripts, "id"]:
            if (
                out[column].isna().any()
                or out[column].astype(str).str.strip().eq("").any()
            ):
                raise ValueError(f"Missing {column} for a qualified council")
        return out[[*keys, *scripts, "id"]]

    a, b = prepare(left), prepare(right)
    if a.empty or b.empty:
        return pd.DataFrame(
            columns=[
                "left_index",
                "right_index",
                "english_edits",
                "local_edits",
                "contested",
            ]
        )
    # A match in either script supplies the exact anchor. Keep ties until
    # both candidate sets have been combined, including cross-script ties.
    hits = []
    for anchor, other in (scripts, scripts[::-1]):
        pairs = a.merge(b, on=[*keys, anchor], suffixes=("_left", "_right"))
        x, y = pairs[other + "_left"], pairs[other + "_right"]
        edits = pd.Series(
            [
                word_edits(i, j, min_length=min_length)
                for i, j in zip(x, y, strict=True)
            ],
            index=pairs.index,
            dtype="Int64",
        )
        pairs[anchor + "_edits"] = 0
        pairs[other + "_edits"] = edits
        hits.append(
            pairs.loc[
                edits.notna(),
                ["id_left", "id_right", "key_en_edits", "key_local_edits"],
            ]
        )
    result = (
        pd.concat(hits, ignore_index=True)
        .drop_duplicates()
        .rename(
            columns={
                "id_left": "left_index",
                "id_right": "right_index",
                "key_en_edits": "english_edits",
                "key_local_edits": "local_edits",
            }
        )
    )
    result["contested"] = result.left_index.duplicated(
        False
    ) | result.right_index.duplicated(False)
    return result


def inventory_lgd(source, output):
    """Keep the full denominator and every original row containing parentheses."""
    columns = [
        "state_code",
        "state_name",
        "district_code",
        "district_name",
        "block_code",
        "block_name",
        "lgd_gp_code",
        "gp_name",
        "gp_name_local",
    ]
    directory = pd.read_parquet(source, columns=columns)
    if directory.lgd_gp_code.isna().any() or not directory.lgd_gp_code.is_unique:
        raise ValueError("Expected one row per LGD council")
    labels = parentheticals(
        directory.rename(columns={"gp_name": "english", "gp_name_local": "local"})
    )
    summary = labels.groupby(["state_code", "state_name"], dropna=False).agg(
        councils=("lgd_gp_code", "size"), with_parentheses=("parenthetical", "sum")
    )
    output.mkdir(exist_ok=True, parents=True)
    labels.loc[labels.parenthetical].to_csv(output / "parentheticals.csv", index=False)
    summary.to_csv(output / "parentheticals_by_state.csv")


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    inventory_lgd(args.source, args.output)
