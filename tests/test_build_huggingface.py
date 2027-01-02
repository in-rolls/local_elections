import json

import pytest

from local_elections.tools import build_huggingface


@pytest.fixture
def release(tmp_path):
    master = tmp_path / "release/data/master"
    master.mkdir(parents=True)
    for name in (
        "master_goa",
        "master_extras",
        "candidates_bihar",
        "supplemental_seat_links",
    ):
        (master / f"{name}.parquet").write_bytes(name.encode())
    manifest = {
        "totals": {"master_rows": 7, "master_states": 1, "candidate_rows": 3},
        "files": [
            {
                "kind": "master",
                "states": ["Goa"],
                "tiers": ["gp_ward"],
                "years": [2012],
                "rows": 7,
            }
        ],
    }
    root = tmp_path / "release"
    (root / "MANIFEST.json").write_text(json.dumps(manifest), encoding="utf-8")
    (root / "CITATION.cff").write_text(
        'cff-version: 1.2.0\nversion: "9.8.7"\n', encoding="utf-8"
    )
    return root


def build(monkeypatch, release, out):
    monkeypatch.setattr("sys.argv", ["build_huggingface", str(release), str(out)])
    return build_huggingface.main()


def test_files_and_counts_come_from_the_release(monkeypatch, tmp_path, release):
    out = tmp_path / "out"
    build(monkeypatch, release, out)
    files = {str(p.relative_to(out)) for p in out.rglob("*") if p.is_file()}
    assert files == {
        "README.md",
        "seats/goa.parquet",
        "candidates/bihar.parquet",
        "extras/extras.parquet",
        "supplements/seat_links.parquet",
    }
    card = (out / "README.md").read_text(encoding="utf-8")
    assert "| Goa | 2012 | `gp_ward` | 7 |" in card
    assert "| Bihar |" not in card
    assert "releases/tag/v9.8.7" in card


def test_an_existing_folder_is_refused(monkeypatch, tmp_path, release):
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(FileExistsError):
        build(monkeypatch, release, out)
    assert not list(out.iterdir())
