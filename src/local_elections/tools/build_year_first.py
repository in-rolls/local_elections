"""Rebuild the national year-first edition from local state checkouts."""

import argparse
import csv
import subprocess
from pathlib import Path

from local_elections.paths import ROOT
from local_elections.tools.export_state_catalog import collection, digest


def rebuild(parent, output):
    with (ROOT / "docs/year_first_revisions.csv").open(encoding="utf-8") as stream:
        pins = list(csv.DictReader(stream))
    states = []
    for pin in pins:
        state = parent / pin["repository"]
        revision = subprocess.check_output(
            ["git", "-C", str(state), "rev-parse", "HEAD"], text=True
        ).strip()
        if revision != pin["revision"]:
            raise ValueError(f"Wrong revision for {state}")
        if digest(state / "data/release/catalog.csv") != pin["catalog_sha256"]:
            raise ValueError(f"Catalog changed in {state}")
        states.append(state)
    count = collection(states, output)
    if digest(output / "catalog.csv") != digest(ROOT / "docs/year_first_catalog.csv"):
        raise ValueError("Combined catalog does not reproduce the recorded edition")
    print(count, "tables reproduced")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("states", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rebuild(args.states, args.output)
