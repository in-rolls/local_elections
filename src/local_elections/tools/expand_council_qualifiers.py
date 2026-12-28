"""Record what supports a parenthetical expansion for a particular LGD code."""

import argparse
import re
from pathlib import Path

import pandas as pd

from local_elections.common.council_qualifiers import name_table, parse_qualifiers
from local_elections.common.runlog import command
from local_elections.paths import ROOT

RULES = ROOT / "docs/council_qualifiers.csv"
REVIEW_DATES = {
    "2020-04-17",
    "2020-11-28",
    "2021-01-11",
    "2022-02-05",
    "2023-02-28",
    "2024-01-31",
    "2025-01-31",
    "2026-12-08",
}


def _stem(series):
    return series.str.lower().str.replace("[^a-z0-9]", "", regex=True)


def village_evidence(labels, panel):
    """Look for a longer printed village name in the same council and year."""
    joined = labels[["lgd_gp_code", "stem", "token"]].merge(
        panel, on="lgd_gp_code", validate="1:m"
    )
    # Record the dated observation rather than assuming a permanent assignment.
    name = joined.village_name.str.strip()
    suffix = name.str.extract(r"([A-Za-z]{3,})[.) ]*$")[0]
    base = name.str.replace(r"[A-Za-z]{3,}[.) ]*$", "", regex=True)
    same = _stem(base).eq(_stem(joined.stem)) & _stem(base).ne("")
    joined["long_form"] = suffix
    hits = joined[same & suffix.notna()].copy()
    # Require the printed letters in order, including Bk in Budruk.
    fits = [
        len(word) > len(abbr) and re.match(".*".join(abbr), word.casefold()) is not None
        for word, abbr in zip(hits.long_form, hits.token, strict=True)
    ]
    return hits.loc[
        fits,
        [
            "lgd_gp_code",
            "snapshot_date",
            "gp_name",
            "village_code",
            "village_name",
            "long_form",
        ],
    ].drop_duplicates()


def expand(inventory, rules, panel, reviewed):
    source = inventory.copy()
    source[["stem", "printed"]] = source.english.str.extract(
        r"^([^()]+)\(([^()]+)\)\s*\.?\s*$"
    )
    source["token"] = source.printed.str.casefold().str.replace(
        r"[.\s]", "", regex=True
    )
    source = source[source.token.str.fullmatch("[a-z]{1,3}", na=False)].copy()
    if not source.lgd_gp_code.is_unique:
        raise ValueError("Expected one parenthetical row per council")
    source["status"] = "unresolved"
    source["expansion"] = ""
    for state, vocab in rules.groupby("state_code"):
        subset = source[source.state_code.eq(state)]
        if subset.empty:
            continue
        parsed = parse_qualifiers(subset, vocab)
        source.loc[subset.index, "status"] = parsed.status.replace(
            {"confirmed": "local_label"}
        )
        source.loc[subset.index, "expansion"] = parsed.expansion.fillna("")
    receipts = village_evidence(source, panel)
    by_code = receipts.assign(form=receipts.long_form.str.casefold()).groupby(
        "lgd_gp_code"
    )
    source["village_forms"] = source.lgd_gp_code.map(
        by_code.form.agg(lambda s: "|".join(sorted(set(s))))
    )
    source["snapshots"] = (
        source.lgd_gp_code.map(by_code.snapshot_date.nunique()).fillna(0).astype(int)
    )
    has_lead = source.snapshots.gt(0) & source.status.isin(
        ["unresolved", "ambiguous", "one_script"]
    )
    source.loc[has_lead, "status"] = "village_lead"
    # A village with a longer name may be only one member of a group council.
    conflict = (
        source.status.eq("local_label")
        & source.village_forms.notna()
        & source.village_forms.ne(source.expansion.str.casefold())
    )
    source.loc[conflict, "status"] = "review"
    source.loc[conflict, "expansion"] = ""
    if reviewed.lgd_gp_code.duplicated().any():
        raise ValueError("Repeated reviewed council")
    for row in reviewed.itertuples():
        match = (
            source.lgd_gp_code.eq(row.lgd_gp_code)
            & source.english.eq(row.english)
            & source.local.eq(row.local)
        )
        proof = receipts[receipts.lgd_gp_code.eq(row.lgd_gp_code)]
        if (
            match.sum() != 1
            or not source.loc[match, "status"].eq("village_lead").all()
            or set(proof.village_code) != {row.village_code}
            or set(proof.long_form.str.casefold()) != {row.long_form.casefold()}
            or set(proof.snapshot_date) != REVIEW_DATES
        ):
            raise ValueError(f"Review changed evidence for {row.lgd_gp_code}")
        source.loc[match, "expansion"] = row.long_form
        source.loc[match, "status"] = "local_and_village"
    fields = [
        "state_code",
        "state_name",
        "district_name",
        "block_name",
        "lgd_gp_code",
        "english",
        "local",
        "printed",
        "token",
        "expansion",
        "status",
        "village_forms",
        "snapshots",
    ]
    return source[fields], receipts


@command("transform", artifact="council_qualifiers")
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("inventory", type=Path)
    parser.add_argument("panel", type=Path)
    parser.add_argument(
        "--register",
        type=Path,
        help="Original LGD register for the all-council name table",
    )
    args = parser.parse_args()
    source = pd.read_csv(args.inventory, dtype=str, keep_default_na=False)
    rules = pd.read_csv(RULES, dtype=str, keep_default_na=False)
    panel = pd.read_parquet(
        args.panel,
        columns=[
            "lgd_gp_code",
            "snapshot_date",
            "gp_name",
            "village_code",
            "village_name",
        ],
        filters=[("lgd_gp_code", "in", source.lgd_gp_code.tolist())],
    )
    reviewed = pd.read_csv(
        RULES.with_name("council_expansions.csv"), dtype=str, keep_default_na=False
    )
    table, receipts = expand(source, rules, panel, reviewed)
    table.to_csv(args.inventory.with_name("qualifier_expansions.csv"), index=False)
    receipts.to_csv(args.inventory.with_name("qualifier_villages.csv"), index=False)

    if args.register:
        labels = pd.read_parquet(
            args.register,
            columns=[
                "state_code",
                "district_code",
                "block_code",
                "lgd_gp_code",
                "gp_name",
                "gp_name_local",
            ],
        ).rename(
            columns={
                "lgd_gp_code": "id",
                "gp_name": "english",
                "gp_name_local": "local",
            }
        )
        expanded = name_table(labels, rules, reviewed=table)
        expanded.to_csv(args.inventory.with_name("council_names.csv"), index=False)


if __name__ == "__main__":
    main()
