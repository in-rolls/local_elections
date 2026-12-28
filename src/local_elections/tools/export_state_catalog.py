"""Export a state's reviewed selections into a new year-first release directory."""

import argparse
import csv
import hashlib
import json
import shutil
import tempfile
from collections import defaultdict
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from local_elections.common.runlog import command
from local_elections.tools.check_state_catalog import validate


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def select(table, filters):
    mask = None
    for field, values in filters.items():
        if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
            raise ValueError("Expected an array of literal source values")
        match = pc.is_in(table[field].cast(pa.string()), value_set=pa.array(values))
        mask = match if mask is None else pc.and_(mask, match)
    if mask is None:
        return pa.array([True] * len(table))
    return mask


def project(table, row):
    # State classifications can use different codes for the same office.
    if "tier" in table.column_names and table["tier"].unique().to_pylist() != [
        row["tier"]
    ]:
        if "tier_source" in table.column_names:
            raise ValueError("Would overwrite tier_source")
        table = table.rename_columns(
            ["tier_source" if c == "tier" else c for c in table.column_names]
        )
    for name in ("year", "body_type", "tier", "record_type", "state"):
        if name not in table.column_names:
            value = int(row[name]) if name == "year" else row[name]
            table = table.append_column(name, pa.repeat(value, len(table)))
    return table


def split_source(source, entries, out, refresh):
    sha = digest(source)
    if not refresh and any(row["source_sha256"] != sha for row in entries):
        raise ValueError(f"Source changed: {source}")
    table = pq.ParquetFile(source).read()
    seen = None
    for row in entries:
        mask = select(table, json.loads(row["where"]))
        if seen is not None and pc.any(pc.and_(mask, seen)).as_py():
            raise ValueError(f"Overlapping selections: {source}")
        seen = mask if seen is None else pc.or_(mask, seen)
        selected = table.filter(mask)
        if not len(selected):
            raise ValueError(f"Empty selection: {row['path']}")
        path = out / row["path"]
        if not path.resolve().is_relative_to(out.resolve()) or path.exists():
            raise ValueError(f"Invalid or duplicate export path: {path}")
        path.parent.mkdir(parents=True, exist_ok=True)
        result = project(selected, row)
        pq.write_table(result, path)
        restored = pq.ParquetFile(path).read()
        # Compare all original cells in source order, including repeated and null rows.
        original = restored.select(restored.column_names[: selected.num_columns])
        if not original.rename_columns(selected.column_names).equals(selected):
            raise ValueError(f"Changed cells: {source}")
        actual = {
            "source_sha256": sha,
            "n_rows": str(len(selected)),
            "sha256": digest(path),
        }
        if not refresh and any(row[key] != value for key, value in actual.items()):
            raise ValueError(f"Changed output: {path}")
        row.update(actual)
    if not pc.all(seen).as_py():
        raise ValueError(f"Unassigned rows: {source}")


def check_inventory(release, sources):
    accounted = set(sources)
    extra = release / "supplements.csv"
    if extra.exists():
        with extra.open(encoding="utf-8", newline="") as stream:
            for row in csv.DictReader(stream):
                path = (release.parent.parent / row["source_table"]).resolve()
                if path in accounted or not path.is_relative_to(release.resolve()):
                    raise ValueError(f"Invalid supplement: {path}")
                if not row["reason"].strip() or digest(path) != row["sha256"]:
                    raise ValueError(f"Changed supplement: {path}")
                if pq.ParquetFile(path).metadata.num_rows != int(row["n_rows"]):
                    raise ValueError(f"Incorrect supplement count: {path}")
                accounted.add(path)
    actual = {p.resolve() for p in release.rglob("*.parquet")}
    if actual != accounted:
        raise ValueError(f"Unreconciled source inventory: {actual ^ accounted}")


def export(root, output, *, refresh=False):
    if output.exists():
        raise FileExistsError(output)
    catalog = root / "data/release/catalog.csv"
    with catalog.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if not rows:
        raise ValueError("Empty catalog")
    if output.resolve().is_relative_to(catalog.parent.resolve()):
        raise ValueError("Export outside the original release")
    # Some states already ship materialized annual tables alongside source files.
    if "where" not in rows[0]:
        if refresh:
            raise ValueError("Use the state builder to change a materialized catalog")
        validate(catalog.parent)
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
            out = Path(tmp) / "release"
            for row in rows:
                dest = out / row["path"]
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(catalog.parent / row["path"], dest)
            shutil.copyfile(catalog, out / "catalog.csv")
            validate(out)
            out.rename(output)
        return len(rows)
    sources = defaultdict(list)
    for row in rows:
        source = (root / row["source_table"]).resolve()
        if not source.is_relative_to((root / "data/release").resolve()):
            raise ValueError(f"Source outside release: {source}")
        sources[source].append(row)
    check_inventory(catalog.parent, sources)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        out = Path(tmp) / "release"
        for source, entries in sources.items():
            split_source(source, entries, out, refresh)
        with (out / "catalog.csv").open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(
                stream, fieldnames=list(rows[0]), lineterminator="\n"
            )
            writer.writeheader()
            writer.writerows(rows)
        validate(out)
        out.rename(output)
    if refresh:
        with tempfile.NamedTemporaryFile(dir=catalog.parent, delete=False) as stream:
            stream.write((output / "catalog.csv").read_bytes())
        Path(stream.name).replace(catalog)
    return len(rows)


def collection(states, output):
    """Keep each state's schemas separate and combine only catalog metadata."""
    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp) / "year-first"
        rows = []
        for root in states:
            with (root / "data/release/catalog.csv").open(
                encoding="utf-8", newline=""
            ) as stream:
                state = next(csv.DictReader(stream))["state"]
            slug = state.lower().replace(" ", "_")
            if not slug.replace("_", "").isalpha():
                raise ValueError(f"Invalid state: {state}")
            dest = stage / slug
            count = export(root, dest)
            print(state, count, "tables verified", flush=True)
            with (dest / "catalog.csv").open(encoding="utf-8", newline="") as stream:
                for row in csv.DictReader(stream):
                    row["path"] = f"{slug}/{row['path']}"
                    rows.append(row)
        with (stage / "catalog.csv").open("w", encoding="utf-8", newline="") as stream:
            fields = list(dict.fromkeys(k for row in rows for k in row))
            writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            writer.writerows(sorted(rows, key=lambda r: r["path"]))
        stage.rename(output)
    return len(rows)


@command("export", artifact="state_catalog")
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("states", nargs="+", type=Path)
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Replace one catalog's hashes and counts after a reviewed source change",
    )
    args = parser.parse_args()
    if len(args.states) == 1:
        count = export(args.states[0], args.output, refresh=args.refresh)
    elif args.refresh:
        parser.error("Refresh one state at a time")
    else:
        count = collection(args.states, args.output)
    print(count, "tables verified")


if __name__ == "__main__":
    main()
