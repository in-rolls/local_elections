"""Validate a state release catalog offline. Pass its data/release directory."""

import argparse
import csv
import hashlib
import re
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from local_elections.common.canon import TIER

OFFICES = {
    "gram_panchayat": ("gp_head", "gp_vice_head", "gp_ward"),
    "panchayat_samiti": ("block_head", "block_vice_head", "block_member"),
    "zilla_parishad": ("zp_head", "zp_member"),
    "gram_kachahari": ("kachahari_head", "kachahari_member"),
    **dict.fromkeys(
        ("municipal_corporation", "municipal_council", "nagar_panchayat"),
        ("ulb_head", "ulb_ward"),
    ),
}
RECORDS = {
    "seat",
    "reservation",
    "nomination",
    "candidate",
    "result",
    "winner",
    "officeholder",
    "affidavit",
    "link_candidate",
}


def check_entry(row):
    if (
        not all(
            (row.get(k) or "").strip()
            for k in ("state", "body_type", "tier", "record_type", "coverage", "path")
        )
        or row.get("year") is None
    ):
        raise ValueError(f"Incomplete catalog entry: {row}")
    if not re.fullmatch(r"[0-9a-f]{64}", row.get("sha256") or ""):
        raise ValueError("Invalid checksum")
    if not re.fullmatch(r"[1-9][0-9]*", str(row.get("n_rows"))):
        raise ValueError("Invalid row count")
    path = Path(row["path"])
    body, tier, kind = row["body_type"], row["tier"], row["record_type"]
    if tier not in TIER or tier not in OFFICES.get(body, ()) or kind not in RECORDS:
        raise ValueError(f"Unknown office or record type: {path}")
    office = tier.replace("ulb_", body + "_")
    year = row["year"]
    cycle = row.get("cycle_year") or year
    if cycle != year and (not year or not re.fullmatch("[1-9][0-9]{3}", cycle)):
        raise ValueError(f"Invalid election cycle: {path}")
    folder = cycle or ("linkage" if kind == "link_candidate" else "historical")
    if year and (not re.fullmatch("[1-9][0-9]{3}", year) or kind == "link_candidate"):
        raise ValueError(f"Invalid year: {path}")
    expected = Path(folder) / f"{office}_{kind}s.parquet"
    if row["path"] != expected.as_posix():
        raise ValueError(f"Expected {expected}, got {path}")
    return path


def check_table(root, row, path):
    year = row["year"]
    file = root / path
    if not file.resolve().is_relative_to(root.resolve()):
        raise ValueError(f"Outside release: {path}")
    with file.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != row["sha256"]:
            raise ValueError(f"Checksum mismatch: {path}")
    table = pq.ParquetFile(file)
    if table.metadata.num_rows != int(row["n_rows"]):
        raise ValueError(f"Row count mismatch: {path}")
    names = table.schema_arrow.names
    if len(names) != len(set(names)):
        raise ValueError(f"Duplicate column in {path}")
    required = {"state", "body_type", "tier", "record_type"}
    if year:
        required.add("year")
    if missing := required.difference(names):
        raise ValueError(f"Missing columns {sorted(missing)}: {path}")
    for column in (
        "year",
        "election_year",
        "tier",
        "body_type",
        "state",
        "record_type",
    ):
        if column in names:
            dtype = table.schema_arrow.field(column).type
            # Preserve printed Mumbai years and integer years from other sources.
            text = pa.types.is_string(dtype) or pa.types.is_large_string(dtype)
            if not text and not (
                column in {"year", "election_year"} and pa.types.is_integer(dtype)
            ):
                raise ValueError(f"Invalid {column} type {dtype}: {path}")
            values = table.read(columns=[column])[column].cast(pa.string()).unique()
            expected_value = year if column == "election_year" else row[column]
            if set(values.to_pylist()) - {expected_value or None}:
                raise ValueError(f"Unexpected {column}: {path}")


def validate(root):
    with (root / "catalog.csv").open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    seen = set()
    if not rows:
        raise ValueError("Empty catalog")
    for row in rows:
        path = check_entry(row)
        if row["path"] in seen or row["state"] != rows[0]["state"]:
            raise ValueError(f"Duplicate path or mixed states: {row['path']}")
        check_table(root, row, path)
        seen.add(row["path"])
    # Materialized releases can keep registered source files at the root.
    sources = {
        Path(source).name
        for row in rows
        if (source := row.get("source_table"))
        and Path(source).parent == Path("data/release")
    }
    extra = (
        {
            p.relative_to(root).as_posix()
            for p in root.rglob("*")
            if p.is_file() and p.suffix.lower() == ".parquet"
        }
        - seen
        - sources
    )
    if extra:
        raise ValueError(f"Uncataloged tables: {sorted(extra)}")
    return len(seen)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path)
    print(f"Validated {validate(parser.parse_args().release)} election tables")
