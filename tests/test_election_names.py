"""Counterexamples to unrestricted abbreviation and Roman numeral expansion."""

import pandas as pd
import pytest

from local_elections.common.election_names import (
    compare_labels,
    direction_parts,
    expand_elections,
)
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
        "A. Kodur One",
        "A. Kodur Two",
        names[2],
    ]
    assert (
        expand("Haryana", names[:2], year=["2010", "2016"]).expanded_name.tolist()
        == names[:2]
    )
    mixed = ["Delhi (I)", "Delhi (II)", "Delhi (N)"]
    assert expand("Haryana", mixed).expanded_name.tolist() == mixed
    assert (
        expand("Haryana", ["Kairu-1", "Kairu-Ii"]).at[1, "expanded_name"] == "Kairu Two"
    )


@pytest.mark.parametrize(
    ("left", "right", "result"),
    [
        ("Kairu 2", "Kairu-1", "number_conflict"),
        ("Sangam1", "Sangam2", "number_conflict"),
        ("Chikhli Budruk", "Chikhali Budruk", "one_edit"),
        ("Chikhli Bu", "Chikhli Bk", "other"),
        ("Chamatha-1", "Chamatha १", "same"),
        ("A. Kodur", "B. Kodur", "marker_review"),
        ("Delhi (N)", "Delhi (S)", "marker_review"),
        ("खेड़ा", "Kheda", "different_scripts"),
        ("मंझरिया 1", "MANJHARIA2", "number_conflict"),
        ("मंझरिया २", "Manjharia 2", "different_scripts"),
        ("मंझरिया २", "Manjharia", "one_sided_number"),
    ],
)
def test_compare_labels(left, right, result):
    assert compare_labels(left, right) == result


def test_section_keys_are_saved_separately_from_words():
    rows = expand(
        "Haryana",
        [
            "Kairu-I",
            "Kairu-II",
            "Kairu-2",
            "Kairu ३",
            "Kairu Ten",
            "07 - Kairu 02",
            "Khanpur (114)",
            "Manakpur2",
            "Other (X)",
        ],
    )
    assert rows.expanded_name.tolist() == [
        "Kairu One",
        "Kairu Two",
        "Kairu Two",
        "Kairu Three",
        "Kairu Ten",
        "07 - Kairu Two",
        "Khanpur (114)",
        "Manakpur2",
        "Other (X)",
    ]
    assert rows.section_key.tolist() == ["1", "2", "2", "3", "", "7|2", "114", "2", ""]
    assert rows.collision.tolist() == [
        False,
        True,
        True,
        False,
        False,
        False,
        False,
        False,
        False,
    ]


def test_saved_keys_control_comparison_before_word_edits():
    assert (
        compare_labels("Kairu Two", "Kairu Two", keys=("2", "3")) == "number_conflict"
    )
    names = ["Kairu No.2", "Kairu No. 2", "Kairu No.२", "Kairu No.02"]
    forms = expand("Haryana", names)
    assert forms.expanded_name.unique().tolist() == ["Kairu No Two"]
    assert forms.section_key.unique().tolist() == ["2"]


def test_direction_order_keeps_stem_and_direction():
    words = {"north", "south", "east", "west", "उत्तर"}
    for name in ["South, Delhi", "Delhi, South", "south delhi", "Delhi South"]:
        assert direction_parts(name, words)[:2] == ("delhi", "south")
    assert direction_parts("North Delhi", words)[:2] == ("delhi", "north")
    assert direction_parts("South A. Kodur", words)[0] == "a. kodur"
    assert (
        direction_parts("मरर उत्तर", words)[:2] == direction_parts("उत्तर मरर", words)[:2]
    )
    for name in [
        "Delhi (S)",
        "South West Delhi",
        "New South Delhi",
        "Delhi",
        "West, A, Delhi",
        "Southwest Delhi",
        "North-East Delhi",
        "South 2",
    ]:
        assert direction_parts(name, words) is None


def test_direction_order_normalizes_equivalent_devanagari_spellings():
    words = {"पूर्वी"}
    left = direction_parts("पूर्वी पहाड़पुर", words)
    right = direction_parts("पहाड़पुर पूर्वी", words)
    assert left[:2] == right[:2]
    assert left[2] != right[2]
