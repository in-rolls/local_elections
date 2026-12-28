"""Import published election supplements at the revisions in the national registry."""

import shutil
import tempfile
from pathlib import Path

from local_elections.common.runlog import command
from local_elections.common.sources import resolve
from local_elections.paths import ROOT


@command("import", artifact="election_supplements")
def main():
    delhi = [
        "persistence/ward_area_overlaps.csv",
        "persistence/wards_2007_2012.parquet",
    ]
    delhi.extend(f"{year}/winners.parquet" for year in (2012, 2017, 2022))
    up = [
        f"{year}/{office}_declared_winner.parquet"
        for year in (2012, 2017)
        for office in ("municipal_council_chair", "nagar_panchayat_chair")
    ]
    bihar = ["2006/gp_head_reservations.parquet", "linkage/mukhiya_2006_2016.parquet"]
    for provider, state, tables in [
        ("local_elections_bihar", "bihar", bihar),
        ("local_elections_delhi", "delhi", delhi),
        (
            "local_elections_maharashtra",
            "maharashtra",
            ["sarpanch_results.parquet", "gp_link_candidates.parquet"],
        ),
        ("local_elections_up", "uttar_pradesh", up),
    ]:
        source, _ = resolve(provider)
        for name in tables:
            destination = (
                ROOT / "data" / state / "release" / name.removeprefix("persistence/")
            )
            destination.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                dir=destination.parent, delete=False
            ) as stream:
                temporary = Path(stream.name)
            try:
                shutil.copyfile(source / "data/release" / name, temporary)
                temporary.replace(destination)
            finally:
                temporary.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
