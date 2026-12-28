import csv
import hashlib
import json
from collections import Counter

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from local_elections.paths import ROOT
from local_elections.tools.check_state_catalog import check_entry, validate
from local_elections.tools.import_maharashtra import RELEASE, REPO, destination


def test_national_paths():
    files = json.loads((ROOT / "data/sources.json").read_text())[REPO]["files"]
    targets = {destination(name) for name in files}
    assert len(targets) == len(files)
    assert all(path.is_relative_to(RELEASE) for path in targets)
    assert RELEASE / "sarpanch_results.parquet" in targets
    for invalid in ["data/release/surprise.csv", "data/maharashtra/release/../raw/a"]:
        with pytest.raises(ValueError, match="Expected a Maharashtra"):
            destination(invalid)


def test_state_contract(tmp_path):
    path = tmp_path / "2017/gp_head_results.parquet"
    path.parent.mkdir()
    fields = {
        "state": ["Maharashtra"],
        "body_type": ["gram_panchayat"],
        "tier": ["gp_head"],
        "record_type": ["result"],
    }
    pq.write_table(pa.table(dict(year=[2017], **fields)), path)
    record = {
        "state": "Maharashtra",
        "year": "2017",
        "cycle_year": "",
        "tier": "gp_head",
        "record_type": "result",
        "body_type": "gram_panchayat",
        "coverage": "Recorded seats",
        "n_rows": 1,
        "path": "2017/gp_head_results.parquet",
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }

    def check(**changes):
        with (tmp_path / "catalog.csv").open("w") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(record))
            writer.writeheader()
            writer.writerow(record | changes)
        return validate(tmp_path)

    assert check() == 1
    for bad_path in (
        "gp_head_results.parquet",
        "2017/gp_head_results_final.parquet",
        "2017/GP_head_results.parquet",
        "2017/gp_head_results.csv",
    ):
        with pytest.raises(ValueError, match="Expected"):
            check(path=bad_path)
    extra = tmp_path / "latest" / "copy.parquet"
    extra.parent.mkdir()
    extra.write_bytes(path.read_bytes())
    with pytest.raises(ValueError, match="Uncataloged"):
        check()
    extra.unlink()
    for change in [
        {"body_type": "gram_kachahari"},
        {"tier": "ulb_ward"},
        {"record_type": "results"},
        {"sha256": "0" * 64},
        {"year": "2018"},
        {"n_rows": 2},
        {"path": "../gp_head_results.parquet"},
    ]:
        with pytest.raises(
            ValueError, match=r"Unknown office|Checksum|Expected|Row count"
        ):
            check(**change)
    for column in [*fields, "year"]:
        data = dict(year=[2017], **fields)
        del data[column]
        pq.write_table(pa.table(data), path)
        with pytest.raises(ValueError, match="Missing"):
            check(sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    for bad_year in (2017.0, True):
        pq.write_table(pa.table(dict(year=[bad_year], **fields)), path)
        with pytest.raises(ValueError, match="year type"):
            check(sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    pq.write_table(pa.table(dict(year=[2016], **fields)), path)
    with pytest.raises(ValueError, match="Unexpected year"):
        check(sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    pq.write_table(pa.table(dict(year=[2018], election_year=[2018], **fields)), path)
    assert (
        check(
            year="2018",
            cycle_year="2017",
            sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        )
        == 1
    )


def test_published_catalog():
    with (ROOT / "docs/year_first_revisions.csv").open(encoding="utf-8") as stream:
        pins = list(csv.DictReader(stream))
    tables = Counter()
    records = Counter()
    seen = set()
    with (ROOT / "docs/year_first_catalog.csv").open(encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            state = row["state"]
            prefix = state.lower().replace(" ", "_") + "/"
            assert row["path"].startswith(prefix)
            assert row["path"] not in seen
            seen.add(row["path"])
            check_entry(row | {"path": row["path"].removeprefix(prefix)})
            tables[state] += 1
            records[state] += int(row["n_rows"])
    assert pins
    assert len(pins) == len(tables)
    assert tables == {p["state"]: int(p["tables"]) for p in pins}
    assert records == {p["state"]: int(p["records"]) for p in pins}
