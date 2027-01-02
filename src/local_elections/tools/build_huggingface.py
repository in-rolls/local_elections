"""Lay out a pooled release for Hugging Face: seats, candidates, extras, supplements.

The Parquet files are copied unchanged from the extracted release archive.
"""

import argparse
import json
import shutil
import sys
from pathlib import Path

from local_elections.common.runlog import command
from local_elections.paths import ROOT
from local_elections.tools.build_manifest import update_readme

REPO = "soodoku/local-elections"

METADATA = """---
pretty_name: Local Elections in India
language: [en, hi, ta, kn, gu, bn]
tags: [elections, india, local-government, reservation]
configs:
- config_name: seats
  data_files: seats/*.parquet
  default: true
- config_name: candidates
  data_files: candidates/*.parquet
- config_name: extras
  data_files: extras/*.parquet
---
"""

LOADING = f"""## Load it

| Folder | One row is |
|---|---|
| `seats/` | one seat in one election; one file per state, same columns |
| `candidates/` | one person who stood; five states |
| `extras/` | one further value a state's source gives for a seat |
| `supplements/` | varies: seats linked across elections, and Rajasthan nomination \
and party counts |

```python
import pandas as pd

repo = "hf://datasets/{REPO}"
seats = pd.read_parquet(f"{{repo}}/seats/uttarakhand.parquet")
candidates = pd.read_parquet(f"{{repo}}/candidates/uttarakhand.parquet")
both = candidates.merge(seats[["row_id", "winner"]], on="row_id")
```

Or load every state with `datasets.load_dataset("{REPO}", "seats")`.

Candidates and extras join to seats on `row_id`. Seat links join on `from_row_id`
and `to_row_id`. The Rajasthan supplements stand alone.
"""


def destination(name):
    if name == "master_extras.parquet":
        return "extras/extras.parquet"
    for prefix, folder in (
        ("master_", "seats"),
        ("candidates_", "candidates"),
        ("supplemental_", "supplements"),
    ):
        if name.startswith(prefix):
            return f"{folder}/{name.removeprefix(prefix)}"
    raise ValueError(f"No Hugging Face folder for {name}")


def section(readme, title):
    return f"## {title}\n" + readme.split(f"\n## {title}\n", 1)[1].split("\n## ", 1)[0]


def card(readme, version):
    docs = f"https://github.com/in-rolls/local_elections/blob/v{version}"
    links = f"""## More

This is [release v{version}](https://github.com/in-rolls/local_elections/releases/tag/v{version})
of [in-rolls/local_elections](https://github.com/in-rolls/local_elections), which has
the code, sources and scanned documents.

- Column definitions: [seats]({docs}/schemas/master.json),
  [candidates]({docs}/schemas/candidates.json) and
  [seat links]({docs}/schemas/seat_links.json)
- [Guide to the pooled tables]({docs}/data/master/readme.md)
- [Coverage by state, year and office]({docs}/docs/coverage.md)
"""
    parts = [
        METADATA,
        readme.split("\n## ", 1)[0],
        LOADING,
        section(readme, "What is covered"),
        section(readme, "Before you use it"),
        links,
    ]
    return "\n\n".join(part.strip("\n") for part in parts) + "\n"


@command("build", artifact="huggingface")
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("release", type=Path, help="extracted pooled_data archive")
    ap.add_argument("out", type=Path, help="new directory to write")
    args = ap.parse_args()

    args.out.mkdir(parents=True)
    for path in sorted((args.release / "data/master").glob("*.parquet")):
        target = args.out / destination(path.name)
        target.parent.mkdir(exist_ok=True)
        shutil.copyfile(path, target)
    citation = (args.release / "CITATION.cff").read_text(encoding="utf-8")
    version = citation.split('\nversion: "', 1)[1].split('"', 1)[0]
    manifest = json.loads((args.release / "MANIFEST.json").read_text(encoding="utf-8"))
    readme = update_readme((ROOT / "README.md").read_text(encoding="utf-8"), manifest)
    (args.out / "README.md").write_text(card(readme, version), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
