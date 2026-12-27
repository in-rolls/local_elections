"""Build source-label tables and replay existing pairs with expanded names."""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from local_elections.common.council_qualifiers import name_table
from local_elections.common.election_names import compare_labels, expand_elections
from local_elections.paths import ROOT

LGD = "e1042d9261256ed8d217b8c12dc76b4a35d1b6ed"
LABEL = [
    "state",
    "year",
    "election_type",
    "district",
    "block",
    "gp_no",
    "gram_panchayat",
]
TIERS = {"gp_head", "gp_ward", "gp_vice_head", "kachahari_head", "kachahari_member"}


def _read(repo, rev, path, columns, digest=None):
    # Many working trees are sparse. Use committed bytes for every state.
    raw = subprocess.check_output(["git", "-C", str(repo), "show", f"{rev}:{path}"])
    if digest and hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"Manifest mismatch for {path}")
    return pq.read_table(pa.BufferReader(raw), columns=columns).to_pandas()


def election_register(files):
    """Group repeated observations of a printed label without inferring identity."""
    tables, pointers, counts = [], [], []
    for path, digest in sorted(files.items()):
        if (
            not path.startswith("data/master/master_")
            or not path.endswith(".parquet")
            or path.endswith("master_extras.parquet")
        ):
            continue
        source = _read(ROOT, "HEAD", path, ["row_id", "tier", *LABEL], digest)
        (state,) = source.state.unique()
        eligible = source[source.tier.isin(TIERS)]
        rows = eligible[eligible.gram_panchayat.fillna("").str.strip().ne("")].copy()
        counts.append((state, len(eligible), len(eligible) - len(rows)))
        if rows.empty:
            continue
        rows[LABEL] = rows[LABEL].astype("string").fillna("")
        rows["label_id"] = rows.groupby(
            LABEL, sort=False, dropna=False
        ).row_id.transform("min")
        pointers.append(rows[["row_id", "label_id"]])
        tables.append(rows.loc[rows.row_id.eq(rows.label_id), ["label_id", *LABEL]])
    lookup = pd.concat(pointers).set_index("row_id")
    if not lookup.index.is_unique:
        raise ValueError("Nonunique source row ID")
    labels = pd.concat(tables, ignore_index=True).sort_values("label_id")
    counts = pd.DataFrame(counts, columns=["state", "source_rows", "missing_name"])
    return labels, lookup, counts


def vocabulary(name):
    return pd.read_csv(ROOT / "docs" / name, dtype=str, keep_default_na=False)


def directory(lgd):
    cols = [
        "lgd_gp_code",
        "state_code",
        "district_code",
        "block_code",
        "gp_name",
        "gp_name_local",
    ]
    data = _read(lgd, LGD, "data/release/lgd_gram_panchayats.parquet", cols)
    labels = data.rename(
        columns={"lgd_gp_code": "id", "gp_name": "english", "gp_name_local": "local"}
    )
    result = name_table(
        labels,
        vocabulary("council_qualifiers.csv"),
        reviewed=vocabulary("qualifier_expansions.csv"),
    )
    # The directory is one snapshot. Do not pool it with historical ballots.
    printed = result[
        ["id", "state_code", "district_code", "block_code", "english"]
    ].copy()
    printed.columns = ["label_id", "state", "district", "block", "gram_panchayat"]
    printed = printed.astype("string").fillna("").assign(year="2026", election_type="")
    series = expand_elections(printed, pd.DataFrame()).set_index("label_id")
    result["collision"] = result.id.map(series.collision)
    result["support_id"] = ""
    take = result.status.isin(["literal", "unchanged"]) & result.id.map(series.rule).eq(
        "roman_series"
    )
    result.loc[take, "expanded_name"] = result.loc[take, "id"].map(series.expanded_name)
    result.loc[take, "section_key"] = result.loc[take, "id"].map(series.section_key)
    result.loc[take, "support_id"] = result.loc[take, "id"].map(series.support_id)
    result.loc[take, "evidence"] = "roman_series"
    result.loc[take, "status"] = "number"
    return result


def check_pairs(pairs):
    """Score the same endpoints twice. Never remove a rival or update a link."""
    pairs = pairs.copy()
    pairs["before"] = [
        compare_labels(row.left_before, row.right_before) for row in pairs.itertuples()
    ]
    pairs["after"] = [
        compare_labels(
            row.left_after,
            row.right_after,
            keys=(row.left_section_key, row.right_section_key),
        )
        for row in pairs.itertuples()
    ]
    one_sided = pairs.before.eq("same") & pairs.after.ne("same")
    pairs.loc[one_sided, "after"] = "asymmetric_expansion"
    return pairs


def replay(output, lgd, files):
    labels = pd.read_parquet(output / "election_names.parquet").set_index("label_id")
    lookup = pd.read_parquet(output / "election_name_rows.parquet").label_id
    register = pd.read_parquet(output / "directory_names.parquet").set_index("id")
    path = "data/master/supplemental_seat_links.parquet"
    links = _read(
        ROOT, "HEAD", path, ["state", "from_row_id", "to_row_id"], files[path]
    )
    bridge = _read(
        lgd,
        LGD,
        "data/release/election_lgd_bridge.parquet",
        ["state", "year", "row_id", "lgd_gp_code", "is_accepted", "link_method"],
    )
    accepted = bridge.loc[bridge.is_accepted].copy()
    used = accepted.duplicated(["state", "year", "lgd_gp_code"], keep=False)
    audit = (
        accepted[used]
        .join(lookup, on="row_id")
        .join(
            labels[["district", "block", "gram_panchayat", "expanded_name"]],
            on="label_id",
        )
    )
    audit.sort_values(["state", "year", "lgd_gp_code"]).to_csv(
        output / "reused_lgd_codes.csv", index=False
    )
    pairs = pd.concat(
        [
            links.rename(
                columns={"from_row_id": "left_id", "to_row_id": "right_id"}
            ).assign(source="election"),
            accepted.rename(columns={"row_id": "left_id", "lgd_gp_code": "right_id"})
            .drop(columns=["is_accepted", "year", "link_method"])
            .assign(source="lgd"),
        ],
        ignore_index=True,
    )
    election = pairs.source.eq("election")
    left = labels.loc[lookup.loc[pairs.left_id]].reset_index().set_axis(pairs.index)
    right = (
        labels.loc[lookup.loc[pairs.loc[election, "right_id"]]]
        .reset_index()
        .set_axis(pairs.index[election])
    )
    target = register.loc[pairs.loc[~election, "right_id"]].set_axis(
        pairs.index[~election]
    )
    if (
        not left.state.eq(pairs.state).all()
        or not right.state.eq(pairs.loc[election, "state"]).all()
    ):
        raise ValueError("Unexpected state for an election row")
    # Keep machine transliterations out of both evidence and comparisons.
    latin = ~left.loc[~election, "gram_panchayat"].str.contains(r"[^\x00-\x7f]")
    for stage, field in [("before", "gram_panchayat"), ("after", "expanded_name")]:
        pairs["left_" + stage] = left[field]
        english = target.english if stage == "before" else target.expanded_name
        local = target.local if stage == "before" else target.expanded_local
        pairs["right_" + stage] = pd.concat(
            [right[field], english.where(latin, local)]
        ).fillna("")
    pairs["left_section_key"] = left.section_key
    pairs["right_section_key"] = pd.concat(
        [
            right.section_key,
            target.section_key.where(latin, target.local_section_key),
        ]
    )
    pairs["collision"] = left.collision | pd.concat([right.collision, target.collision])
    pairs["used_other_endpoint"] = False
    first = left.loc[election]
    pairs.loc[election, "used_other_endpoint"] = first.support_id.eq(
        right.label_id
    ) | right.support_id.eq(first.label_id)
    pairs["year"] = left.year
    pairs["right_year"] = right.year.reindex(pairs.index, fill_value="2026")
    changed = pairs.left_before.ne(pairs.left_after) | pairs.right_before.ne(
        pairs.right_after
    )
    checks = check_pairs(pairs.loc[changed])
    checks.to_csv(output / "changed_name_pairs.csv", index=False)
    print(pd.crosstab([checks.source, checks.before], checks.after))
    print(
        f"{len(links):,} election pairs, "
        f"{len(accepted):,} accepted of {len(bridge):,} LGD rows"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lgd", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    output = args.output
    output.mkdir(exist_ok=True, parents=True)
    files = {
        x["path"]: x["sha256"]
        for x in json.loads((ROOT / "MANIFEST.json").read_text())["files"]
    }
    labels, lookup, counts = election_register(files)
    names = expand_elections(labels, vocabulary("election_suffixes.csv"))
    names.to_parquet(output / "election_names.parquet", index=False)
    lookup.to_parquet(output / "election_name_rows.parquet")
    names[names.rule.ne("as_printed") | names.collision].sort_values(
        ["state", "district", "block", "year", "gram_panchayat"]
    ).to_csv(output / "election_expansions.csv", index=False)
    summary = names.groupby("state").agg(
        labels=("label_id", "size"),
        expanded=(
            "rule",
            lambda s: s.isin(
                ["decimal_section", "roman_series", "printed_in_block"]
            ).sum(),
        ),
        collision_labels=("collision", "sum"),
    )
    totals = (
        counts.join(summary, on="state").fillna(0).astype(dict.fromkeys(summary, int))
    )
    totals.to_csv(output / "election_name_counts.csv", index=False)
    directory(args.lgd).to_parquet(output / "directory_names.parquet", index=False)
    replay(output, args.lgd, files)


if __name__ == "__main__":
    main()
