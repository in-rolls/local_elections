"""Import the published ward and chairperson tables used for urban comparisons."""

import shutil
import tempfile
from pathlib import Path

from local_elections.common.sources import resolve
from local_elections.paths import ROOT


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
    for provider, state, tables in [
        ("local_elections_delhi", "delhi", delhi),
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
