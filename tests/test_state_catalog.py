import csv
import hashlib
import json

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from local_elections.paths import ROOT
from local_elections.tools.check_state_catalog import validate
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
    pq.write_table(pa.table({"year": [2017], "tier": ["gp_head"]}), path)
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
    for change in [
        {"body_type": "gram_kachahari"},
        {"tier": "ulb_ward"},
        {"sha256": "0" * 64},
        {"year": "2018"},
        {"n_rows": 2},
        {"path": "../gp_head_results.parquet"},
    ]:
        with pytest.raises(
            ValueError, match=r"Unknown office|Checksum|Expected|Row count"
        ):
            check(**change)
    pq.write_table(pa.table({"year": [2016]}), path)
    with pytest.raises(ValueError, match="Unexpected year"):
        check(sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    pq.write_table(pa.table({"election_year": [2018]}), path)
    assert (
        check(
            year="2018",
            cycle_year="2017",
            sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        )
        == 1
    )
