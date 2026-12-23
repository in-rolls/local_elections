import csv
import json

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from local_elections.tools.export_state_catalog import export


@pytest.fixture
def mixed(tmp_path):
    release = tmp_path / "data/release"
    release.mkdir(parents=True)
    pq.write_table(
        pa.table({"tier": ["vp_ward", "dp_ward", "vp_ward"], "votes": [1, None, 1]}),
        release / "mixed.parquet",
    )
    rows = []
    for body, tier, code in [
        ("gram_panchayat", "gp_ward", "vp_ward"),
        ("zilla_parishad", "zp_member", "dp_ward"),
    ]:
        rows.append(
            {
                "state": "Tamil Nadu",
                "body_type": body,
                "tier": tier,
                "record_type": "result",
                "year": "2019",
                "coverage": "Test",
                "path": f"2019/{tier}_results.parquet",
                "source_table": "data/release/mixed.parquet",
                "where": json.dumps({"tier": [code]}),
                "source_sha256": "",
                "sha256": "",
                "n_rows": "",
            }
        )
    return rows


def write(root, rows):
    with (root / "data/release/catalog.csv").open("w") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def test_roundtrip(tmp_path, mixed):
    write(tmp_path, mixed)
    assert export(tmp_path, tmp_path / "fresh", refresh=True) == 2
    assert export(tmp_path, tmp_path / "export") == 2
    t = pq.read_table(tmp_path / "export/2019/gp_ward_results.parquet")
    assert t["votes"].to_pylist() == [1, 1]
    assert t["tier_source"].to_pylist() == ["vp_ward"] * 2
    assert (
        pq.read_table(tmp_path / "export/2019/zp_member_results.parquet")[
            "votes"
        ].null_count
        == 1
    )
    with pytest.raises(FileExistsError):
        export(tmp_path, tmp_path / "export")
    pq.write_table(t, tmp_path / "data/release/mixed.parquet")
    with pytest.raises(ValueError, match="Source changed"):
        export(tmp_path, tmp_path / "other")


def test_bad_selection(tmp_path, mixed):
    write(tmp_path, mixed[:1])
    with pytest.raises(ValueError, match="Unassigned rows"):
        export(tmp_path, tmp_path / "out", refresh=True)
    mixed[1]["where"] = mixed[0]["where"]
    write(tmp_path, mixed)
    with pytest.raises(ValueError, match="Overlapping"):
        export(tmp_path, tmp_path / "out", refresh=True)
    assert not (tmp_path / "out").exists()
    pq.write_table(pa.table({"x": [1]}), tmp_path / "data/release/missing.parquet")
    with pytest.raises(ValueError, match="Unreconciled"):
        export(tmp_path, tmp_path / "out", refresh=True)
