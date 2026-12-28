"""Inventory existing Parquet releases before migrating them to year-first catalogs."""

import argparse
import csv
import subprocess
import sys
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from local_elections.common.runlog import command


def inventory(repo, ref):
    # Sparse checkouts omit many tables. Read the selected Git tree, never local edits.
    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args])

    revision = git("rev-parse", "--verify", ref + "^{commit}").decode().strip()
    tree = revision + ":data/release"
    paths = git("ls-tree", "-r", "--name-only", "-z", tree).decode().split("\0")
    for name in sorted(paths):
        if not name.endswith(".parquet"):
            continue
        folder = name.split("/")[0]
        year = folder if len(folder) == 4 and folder.isdigit() else ""
        source = pa.BufferReader(git("show", tree + "/" + name))
        parquet = pq.ParquetFile(source)
        keys = ["year", "election_year", "tier", "office", "post_id"]
        fields = [k for k in keys if k in parquet.schema_arrow.names]
        table = parquet.read(columns=fields)
        values = {
            k: sorted(str(v) for v in table[k].unique().to_pylist() if v is not None)
            for k in fields
        }
        years = set(values.get("year", []) + values.get("election_year", []))
        yield {
            "repository": repo.name,
            "revision": revision,
            "path": name,
            "rows": parquet.metadata.num_rows,
            "folder_year": year,
            "table_years": "|".join(sorted(years)),
            "other_year_present": int(bool(year and years - {year})),
            "tier": "|".join(values.get("tier", [])),
            "office": "|".join(values.get("office", [])),
            "distinct_post_ids": len(values["post_id"]) if "post_id" in fields else "",
        }


@command("inventory", artifact="state_tables")
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repositories", nargs="+", type=Path)
    parser.add_argument("--ref", default="origin/main")
    args = parser.parse_args()
    writer = None
    for repo in args.repositories:
        for row in inventory(repo, args.ref):
            if writer is None:
                writer = csv.DictWriter(
                    sys.stdout, fieldnames=list(row), lineterminator="\n"
                )
                writer.writeheader()
            writer.writerow(row)


if __name__ == "__main__":
    main()
