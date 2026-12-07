"""Publish the Delhi provider's revision-pinned ward area intersections."""

import shutil
import tempfile
from pathlib import Path

from local_elections.common.sources import resolve
from local_elections.paths import ROOT


def main():
    source, _ = resolve("local_elections_delhi")
    name = "ward_area_overlaps.csv"
    destination = ROOT / "data/delhi/release" / name
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        shutil.copyfile(source / "data/release/persistence" / name, temporary)
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
