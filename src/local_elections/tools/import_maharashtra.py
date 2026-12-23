"""Import final Maharashtra tables from the source revision in the pooled registry."""

import argparse
import hashlib
import json
import shutil
import tempfile
from pathlib import Path

from local_elections.common import sources
from local_elections.common.adapters.maharashtra import RELEASE, REPO
from local_elections.common.runlog import command
from local_elections.paths import ROOT


def destination(name):
    path = Path(name)
    if path in {
        Path("data/release/sarpanch_results.parquet"),
        Path("data/release/gp_link_candidates.parquet"),
    }:
        return RELEASE / path.name
    if not path.is_relative_to(RELEASE) or ".." in path.parts:
        raise ValueError(f"Expected a Maharashtra release file: {name}")
    return path


@command("import", artifact="maharashtra_release")
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    files = json.loads((ROOT / "data/sources.json").read_text())[REPO]["files"]
    targets = {name: destination(name) for name in files}
    if len(set(targets.values())) != len(files):
        raise ValueError("Duplicate Maharashtra release destination")
    source = None if args.check else sources.resolve(REPO)[0]
    for name, expected in files.items():
        target = ROOT / targets[name]
        if (
            target.is_file()
            and hashlib.sha256(target.read_bytes()).hexdigest() == expected
        ):
            continue
        if args.check:
            raise ValueError(f"Missing or modified Maharashtra release file: {name}")
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as stream:
            temporary = Path(stream.name)
        try:
            shutil.copyfile(source / name, temporary)
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
    print(f"Verified {len(files)} Maharashtra release files")


if __name__ == "__main__":
    main()
