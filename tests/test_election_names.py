"""Counterexamples to unrestricted abbreviation and Roman numeral expansion."""

import pandas as pd
import pytest

from local_elections.common.election_names import compare_labels, expand_elections
from local_elections.tools.compare_election_names import vocabulary


def expand(state, names, **context):
    data = pd.DataFrame(
        {
            "label_id": [str(i) for i in range(len(names))],
            "year": "2010",
            "state": state,
            "district": "D",
            "block": "B",
            "election_type": "",
            "gram_panchayat": names,
        }
    ).assign(**context)
    return expand_elections(data.astype("string"), vocabulary("election_suffixes.csv"))


def test_different_states_and_scripts():
    printed = ["किनाथ म०", "किनाथ मल्ला", "किनाथ मध्य"]
    for state, idx in [("Uttarakhand", 1), ("Bihar", 2)]:
        result = expand(state, printed, year=["2019", "2008", "2021"])
        assert result.at[0, "expanded_name"] == printed[idx]
        assert result.at[0, "support_id"] == str(idx)
        assert not result.collision.any()
    assert expand("Uttar Pradesh", printed).expanded_name.tolist() == printed


def test_budruk_requires_local_evidence():
    names = [
        "Kalas Bu.",
        "Kalas (Bk)",
        "Kalas Budruk",
        "Kalas Kh.",
        "Kalas Khurd",
        "Kalas (B)",
    ]
    labels = expand(
        "Maharashtra", names, year=["2010", "2011", "2012", "2010", "2012", "2010"]
    )
    assert labels.expanded_name.tolist() == [names[2]] * 3 + [names[4]] * 2 + [names[5]]
    assert expand("Telangana", names).expanded_name.tolist() == names
    for block in [["B", "A"], ["", ""]]:
        assert (
            expand("Maharashtra", names[1:3], block=block).at[0, "rule"]
            == "unconfirmed"
        )


def test_full_word_must_be_unique_and_in_same_district():
    names = ["खेड़ा त0", "खेड़ा तल्ला", "खेड़ा तल्ली"]
    assert expand("Uttarakhand", names).at[0, "rule"] == "unconfirmed"
    assert (
        expand("Uttarakhand", names[:2], district=["A", "B"]).at[0, "rule"]
        == "unconfirmed"
    )
    assert expand("Uttarakhand", names[:2]).collision.all()


def test_sections_require_a_series_and_preserve_other_initials():
    names = ["A. Kodur-I", "A. Kodur-II", "B. Kodur-I"]
    assert expand("Haryana", names).expanded_name.tolist() == [
        "A. Kodur 1",
        "A. Kodur 2",
        names[2],
    ]
    assert (
        expand("Haryana", names[:2], year=["2010", "2016"]).expanded_name.tolist()
        == names[:2]
    )
    mixed = ["Delhi (I)", "Delhi (II)", "Delhi (N)"]
    assert expand("Haryana", mixed).expanded_name.tolist() == mixed
    assert (
        expand("Haryana", ["Kairu-1", "Kairu-Ii"]).at[1, "expanded_name"] == "Kairu 2"
    )


@pytest.mark.parametrize(
    ("left", "right", "result"),
    [
        ("Kairu 2", "Kairu-1", "number_review"),
        ("Sangam1", "Sangam2", "number_review"),
        ("Chikhli Budruk", "Chikhali Budruk", "one_edit"),
        ("Chikhli Bu", "Chikhli Bk", "other"),
        ("Chamatha-1", "Chamatha १", "same"),
        ("A. Kodur", "B. Kodur", "marker_review"),
        ("Delhi (N)", "Delhi (S)", "marker_review"),
        ("खेड़ा", "Kheda", "different_scripts"),
    ],
)
def test_compare_labels(left, right, result):
    assert compare_labels(left, right) == result
