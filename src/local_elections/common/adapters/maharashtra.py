"""Mumbai ward tables published by the Maharashtra project."""

import csv
from pathlib import Path

STATE = "Maharashtra"
REPO = "local_elections_maharashtra"
URL = f"https://github.com/in-rolls/{REPO}"
RELEASE = Path("data/maharashtra/release")
YEARS = ("2012", "2017")
SUPERSEDES = {(STATE, year, "ulb_ward") for year in YEARS}
DECLARED = {f"maharashtra/ulb_ward/{year}": 227 for year in YEARS}


def slices(directory):
    for year in YEARS:
        dataset_id = f"maharashtra/ulb_ward/{year}"
        with (directory / RELEASE / f"ulb_ward_{year}.csv").open() as stream:
            rows = list(csv.DictReader(stream))
        if (
            len(rows) != DECLARED[dataset_id]
            or len({r["ward_no"] for r in rows}) != 227
        ):
            raise ValueError(f"Expected one row for each of 227 wards in {year}")
        yield {
            "dataset_id": dataset_id,
            "state": STATE,
            "rows": rows,
            "provenance_level": "page",
            "unit_of_observation": "seat",
        }
