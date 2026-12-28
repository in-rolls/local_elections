"""Check the places that look alike even when the section is different."""

import pandas as pd
import pytest

from local_elections.common.council_linkage import check_council_pairs, section_numbers


def test_read_numbers_before_fold():
    assert section_numbers("नगर (०२)", roman=False) == (2,)
    assert section_numbers("Khera-I", roman=True) == (1,)
    assert section_numbers("V Nagar", roman=False) == ()
    assert section_numbers("Xavier IV", roman=True) == (4,)
    assert section_numbers("ग्राम ३ / ४", roman=False) == (3, 4)


def proposals():
    return pd.DataFrame(
        {
            "left_index": range(6),
            "right_index": range(10, 16),
            "block_left": "A",
            "block_right": "A",
            "name_left": ["Khera II", "Khera 1", "Mali 1", "A Bu", "A २", "X"],
            "name_right": ["Khera २", "Khera 2", "Mali", "A Kh", "A 2", "X"],
            "qualifier_left": ["", "", "", "budruk", "east", None],
            "qualifier_right": ["", "", "", "khurd", "", ""],
        }
    )


def test_missing_is_different_from_disagreement():
    result = check_council_pairs(proposals(), roman=True)
    assert result.decision.tolist() == [
        "candidate",
        "conflict",
        "review",
        "conflict",
        "review",
        "review",
    ]
    assert result.name_left.tolist() == proposals().name_left.tolist()


def test_reject_reused_destination_and_bad_blocks():
    with pytest.raises(ValueError, match="one proposal"):
        check_council_pairs(proposals().assign(right_index=1))
    with pytest.raises(ValueError, match="crosses"):
        check_council_pairs(proposals().assign(block_left="B"))
    with pytest.raises(ValueError, match="Missing"):
        check_council_pairs(proposals().assign(block_left=None))


def test_no_shared_block_keeps_output_schema():
    empty = check_council_pairs(proposals().iloc[:0])
    assert empty.empty
    assert {"numbers_left", "numbers_right", "decision"} <= set(empty.columns)


def test_numeric_conflict_survives_an_unknown_qualifier():
    pair = proposals().iloc[[1]].assign(qualifier_left=None)
    assert check_council_pairs(pair).decision.item() == "conflict"


def test_section_comparison_on_parquet_strings():
    sample = proposals().astype(
        {"name_left": "string[pyarrow]", "name_right": "string[pyarrow]"}
    )
    assert check_council_pairs(sample, roman=True).decision.tolist() == [
        "candidate",
        "conflict",
        "review",
        "conflict",
        "review",
        "review",
    ]


def test_review_existing_up_number_conflict():
    # Gorakhpur / Bharohiya in the 2021 council crosswalk.
    pair = pd.DataFrame(
        [
            {
                "left_index": "up2021__51060",
                "right_index": 66566,
                "name_left": "मंझरिया 1",
                "name_right": "Manjharia2",
                "block_left": 277620,
                "block_right": 277620,
                "qualifier_left": "",
                "qualifier_right": "",
            }
        ]
    )
    assert check_council_pairs(pair).decision.item() == "conflict"


@pytest.mark.parametrize(
    ("left", "right", "decision"),
    [
        ("A. Kodur", "B. Kodur", "conflict"),
        ("Const (a)", "Const (b)", "conflict"),
        ("Delhi (s)", "Delhi (N)", "conflict"),
        ("Delhi (N)", "Delhi", "review"),
        ("Chamatha-I", "Chamatha-II", "conflict"),
        ("Sippi-XIII", "Sippi-XIV", "conflict"),
        ("Sippi-XIV", "Sippi-१४", "candidate"),
        ("Chamatha-Ⅰ", "Chamatha-1", "candidate"),
    ],
)
def test_exact_designators(left, right, decision):
    pair = proposals().iloc[:1].assign(name_left=left, name_right=right)
    assert check_council_pairs(pair, roman=True).decision.item() == decision


def test_numeric_check_survives_spelling_out_the_name():
    # Even an overly aggressive spelling fold cannot erase a saved section.
    pairs = (
        proposals()
        .iloc[:2]
        .assign(
            expanded_name_left="Kairu Two",
            expanded_name_right="Kairu Two",
            section_key_left="2",
            section_key_right=["2", "3"],
        )
    )
    assert check_council_pairs(pairs).decision.tolist() == ["candidate", "conflict"]


def test_local_sections_survive_identical_english_expansions():
    pairs = (
        proposals()
        .iloc[:5]
        .assign(
            name_left="Agoti No. 2",
            name_right="Agoti No.2",
            expanded_name_left="Agoti No Two",
            expanded_name_right="Agoti No Two",
            qualifier_left="",
            qualifier_right="",
            section_key_left=["2", "2", "", "", "2"],
            section_key_right=["2", "2", "", "", "2"],
            local_section_key_left=["2", "", "1", "1", "1"],
            local_section_key_right=["1", "2", "2", None, "1"],
        )
    )
    assert check_council_pairs(pairs).decision.tolist() == [
        "conflict",
        "candidate",
        "conflict",
        "review",
        "conflict",
    ]


@pytest.mark.parametrize(
    ("a", "b", "decision"),
    [
        ("Chikhli Bu", "Chikhli Bk", "review"),
        ("Mor East", "More East", "review"),
        ("Nagla Ram", "Nagla Rao", "review"),
        ("Chikhli Budruk", "Chikhali Budruk", "candidate"),
        ("Shahbazpur", "Shahbaazpur", "candidate"),
        ("Rampur", "Rangpur", "review"),
    ],
)
def test_guard_after_scoring_expanded_names(a, b, decision):
    row = proposals().iloc[:1].assign(name_left=a, name_right=b)
    assert check_council_pairs(row).decision.item() == decision


def test_approved_expansions_precede_short_word_guard():
    row = (
        proposals()
        .iloc[:1]
        .assign(
            name_left="Chikhli Bu",
            name_right="Chikhali (Bk)",
            expanded_name_left="Chikhli Budruk",
            expanded_name_right="Chikhali Budruk",
            qualifier_left="budruk",
            qualifier_right="budruk",
        )
    )
    assert check_council_pairs(row).decision.item() == "candidate"
