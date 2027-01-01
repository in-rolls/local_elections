"""Pin the corpus, so a citation means one thing.

Without this there is no way to say "the data as of March". A tag alone is not
enough either: it pins this repository's tree, but the master is built from
siblings that live elsewhere and move on their own schedule, so a row's origin
is only reproducible if the sibling's commit is written down beside it.

Writes MANIFEST.json with file hashes, schemas and input revisions, and the
coverage table in README.md, which is counted from it.

**Two builds from the same tree must be byte-identical**, or verification fails
on somebody else's machine for no reason. That rules out a wall-clock timestamp,
so the manifest is dated by the git commit rather than by when it was generated.
It also rules out trusting a dirty sibling: rows attributed to a commit did not
come from that commit, so `dirty` is recorded and release-check refuses.
"""

import argparse
import collections
import csv
import gzip
import hashlib
import json
import subprocess
import sys

import pyarrow as pa
import pyarrow.parquet as pq

from local_elections.common import adapters, datasets
from local_elections.common import master as M
from local_elections.common.runlog import command
from local_elections.paths import ROOT

MANIFEST_JSON = ROOT / "MANIFEST.json"
README = ROOT / "README.md"
START, END = "<!-- coverage:start -->", "<!-- coverage:end -->"

# Bumped whenever MASTER_COLUMNS changes, so a consumer can tell a schema change
# from a data change without diffing the header.
SCHEMA_VERSION = 5


def git(directory, *args):
    try:
        return subprocess.run(
            ["git", "-C", str(directory), *args],
            capture_output=True,
            text=True,
            timeout=60,
        ).stdout.strip()
    except (subprocess.SubprocessError, OSError):
        return ""


# The files this writes do not count. Writing them dirties the tree, so a build
# that checked plain `git status` reported clean on its first run and dirty on
# its second - the manifest recording a fact its own existence changed.
GENERATED = ("MANIFEST.json", "README.md")
RELEASE_INPUTS = [".", *(f":(exclude){path}" for path in GENERATED)]


def repo_state(directory, paths=None):
    scope = list(paths or [])
    if scope:
        commit = git(directory, "log", "-1", "--format=%H", "--", *scope)
        changed = git(directory, "status", "--porcelain", "--", *scope)
    else:
        commit = git(directory, "rev-parse", "HEAD")
        changed = git(directory, "status", "--porcelain")
    changed = [line for line in changed.split("\n") if line.strip()]
    return {
        "commit": commit,
        "committed_utc": git(directory, "show", "-s", "--format=%cI", commit),
        "dirty": bool(changed),
    }


def digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            sha.update(chunk)
    return sha.hexdigest()


def read(path):
    """Rows from a published table - parquet, or CSV for the two diagnostics.

    Every parquet column is a string by construction (see
    `build_master.write_parquet`), so this returns the same shape either way and
    nothing downstream has to know which format it got.
    """
    if path.suffix == ".parquet":
        return pq.read_table(path).to_pylist()
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8", errors="replace") as fh:
        return list(csv.DictReader(fh))


def describe(path, rows):
    """One file's entry. Row-level facts come from the rows, not the filename."""
    entry = {
        "path": str(path.relative_to(ROOT)),
        "sha256": digest(path),
        "bytes": path.stat().st_size,
        "rows": len(rows),
    }
    if not rows:
        return entry
    first = rows[0]
    if "dataset_id" in first:
        entry["dataset_ids"] = sorted({r["dataset_id"] for r in rows})
    for column, key in (
        ("provenance_level", "provenance_level"),
        ("listing_scope", "listing_scopes"),
        ("tier", "tiers"),
        ("state", "states"),
        ("year", "years"),
    ):
        if column in first:
            entry[key] = sorted({r[column] for r in rows if r[column]})
    if "seat_key_unique" in first:
        entry["rows_identifying_a_distinct_seat"] = sum(
            1 for r in rows if r["seat_key_unique"] == "1"
        )
    return entry


def supplemental_entries():
    """Pin registered supplements and adjacent release metadata without pooling them."""
    paths = set()
    for state, spec in datasets.registry().items():
        for relative in spec.get("metadata", []):
            path = ROOT / "data" / state / relative
            if not path.is_file():
                raise FileNotFoundError(f"Registered metadata is missing: {path}")
            paths.add(path)
        for relative in spec["supplemental"]:
            path = ROOT / "data" / state / relative
            if not path.is_file():
                raise FileNotFoundError(f"Registered supplement is missing: {path}")
            paths.add(path)
            for pattern in (
                "*.schema.json",
                "*schema.json",
                "dictionary.csv",
                "audit.json",
                "profile.json",
                "README.md",
                "checksums.json",
            ):
                paths.update(path.parent.glob(pattern))
    entries = []
    for path in sorted(paths):
        entry = {
            "path": str(path.relative_to(ROOT)),
            "sha256": digest(path),
            "bytes": path.stat().st_size,
            "kind": "supplemental",
        }
        if path.suffix == ".parquet":
            metadata = pq.read_metadata(path)
            entry["rows"] = metadata.num_rows
            entry["schema"] = {
                f.name: str(f.type) for f in metadata.schema.to_arrow_schema()
            }
        entries.append(entry)
    return entries


def build():
    here = repo_state(ROOT, RELEASE_INPUTS)
    files, totals = [], collections.Counter()

    master_dir = ROOT / "data" / "master"
    for path in sorted(
        list(master_dir.glob("master_*.parquet"))
        + list(master_dir.glob("master_*.csv*"))
        + list(master_dir.glob("candidates_*.parquet"))
        + list(master_dir.glob("supplemental_*.parquet"))
    ):
        rows = read(path)
        if path.name.startswith("candidates_"):
            kind = "candidates"
        elif path.name.startswith("supplemental_"):
            kind = "supplemental"
        else:
            kind = "master"
        files.append(dict(describe(path, rows), kind=kind))
        if kind == "candidates":
            totals["candidate_rows"] += len(rows)
        elif kind == "supplemental":
            totals["supplemental_rows"] += len(rows)
        # Not every master_* file is a state. Miss one of these three and its
        # rows land in the headline count and it is counted as a state - the
        # extras table alone would add 3.4M rows and a thirteenth state, with
        # every check still passing.
        elif path.name not in (
            "master_extras.parquet",
            "master_dropped.csv",
            "master_key_collisions.csv",
        ):
            totals["master_rows"] += len(rows)
            totals["master_states"] += 1

    # every parsed per-state file too, so a tag pins the whole corpus and not
    # only the pooled view of it
    for path, rows in datasets.parsed():
        files.append(dict(describe(path, rows), kind="parsed"))
        totals["parsed_rows"] += len(rows)

    files.extend(supplemental_entries())

    # A pinned sibling is read from its commit in data/sources.json, with every
    # file hash-checked, so that commit - not whatever the neighbouring checkout
    # has at HEAD - is where its rows came from.
    pins = json.loads((ROOT / "data" / "sources.json").read_text())
    siblings = []
    providers = {name: (a.REPO, a.URL) for name, a in adapters.REGISTRY.items()}
    for repo, spec in pins.items():
        if state := spec.get("supplement_state"):
            if state in providers:
                raise ValueError(f"{state} already has a pooled adapter")
            providers[state] = (repo, f"https://github.com/in-rolls/{repo}")
    for name, (repo, url) in sorted(providers.items()):
        directory = ROOT.parent / repo
        entry = {
            "state": name,
            "repo": repo,
            "url": url,
            "present": directory.exists(),
        }
        if repo in pins:
            ref = pins[repo]["ref"]
            entry.update({"commit": ref, "dirty": False, "pinned": True})
            if directory.exists():
                entry["committed_utc"] = git(
                    directory, "show", "-s", "--format=%cI", ref
                )
        elif directory.exists():
            entry.update(repo_state(directory))
        siblings.append(entry)

    return {
        "schema_version": SCHEMA_VERSION,
        "release": "",
        # The commit this was BUILT FROM, which is necessarily the parent of
        # the commit that contains it - a file cannot record the hash of the
        # commit it is part of. Named so nobody reads it as "the release
        # commit". The SHA-256s below are what actually pins the data; this is
        # for tracing which tree produced them.
        "built_from_commit": here["commit"],
        # the commit's date, not the wall clock: two builds from one tree must
        # be byte-identical or verification fails for no reason
        "committed_utc": here["committed_utc"],
        "dirty": here["dirty"],
        # Parquet stamps `created_by: parquet-cpp-arrow version <x>` into every
        # footer, so upgrading pyarrow changes every SHA-256 below without a
        # single value changing. Recorded so that reads as what it is instead of
        # looking like the corpus moved.
        "written_by": f"pyarrow {pa.__version__}",
        "master_columns": [M.published(c) for c in M.MASTER_COLUMNS],
        "candidate_columns": [M.published(c) for c in M.CANDIDATE_COLUMNS],
        "totals": dict(totals),
        "sibling_repos": siblings,
        "files": files,
    }


def coverage_block(manifest):
    states = [
        f
        for f in manifest["files"]
        if f["kind"] == "master" and f.get("states") and f.get("tiers")
    ]
    totals = manifest["totals"]
    lines = [
        f"{totals['master_rows']:,} rows, one per seat per election, in "
        f"{totals['master_states']} states, and {totals['candidate_rows']:,} "
        "candidate rows.",
        "",
        "| State | Election years | Offices (`tier`) | Rows |",
        "|---|---|---|---:|",
    ]
    for entry in states:
        years = ", ".join(str(year) for year in entry["years"])
        tiers = ", ".join(f"`{tier}`" for tier in entry["tiers"])
        lines.append(
            f"| {entry['states'][0]} | {years} | {tiers} | {entry['rows']:,} |"
        )
    return "\n".join(lines)


def update_readme(text, manifest):
    head, rest = text.split(START, 1)
    tail = rest.split(END, 1)[1]
    return f"{head}{START}\n\n{coverage_block(manifest)}\n\n{END}{tail}"


@command("build", artifact="manifest")
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--release", default="", help="tag this manifest describes")
    ap.add_argument(
        "--check",
        action="store_true",
        help="fail if the manifest on disk is out of date",
    )
    args = ap.parse_args()

    manifest = build()
    if args.release:
        manifest["release"] = args.release
    text = json.dumps(manifest, indent=2, sort_keys=True) + "\n"

    if args.check:
        current = (
            MANIFEST_JSON.read_text(encoding="utf-8") if MANIFEST_JSON.exists() else ""
        )
        if current != text:
            print("MANIFEST.json is out of date - run `make manifest`")
            return 1
        print(f"  manifest current: {len(manifest['files'])} files")
        return 0

    MANIFEST_JSON.write_text(text, encoding="utf-8")
    readme = README.read_text(encoding="utf-8")
    README.write_text(update_readme(readme, manifest), encoding="utf-8")
    print(f"\n{len(manifest['files'])} files -> MANIFEST.json")
    print(
        f"  {manifest['totals'].get('master_rows', 0):,} pooled seat-event records, "
        f"{manifest['totals'].get('parsed_rows', 0):,} parsed rows"
    )
    dirty = [s["repo"] for s in manifest["sibling_repos"] if s.get("dirty")]
    if manifest["dirty"] or dirty:
        print(
            f"  uncommitted changes in: "
            f"{['local_elections'] * manifest['dirty'] + dirty}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
