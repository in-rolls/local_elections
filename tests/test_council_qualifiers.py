"""State vocabulary, ambiguity and one-to-one claims on council names."""

import pandas as pd
import pytest

from local_elections.common.council_qualifiers import (
    parentheticals,
    parse_qualifiers,
    propose_qualified,
)


def directions():
    # LGD 97578 and 97579, Jamalpur block, Bihar.
    return pd.DataFrame(
        {
            "state_code": 10,
            "code": ["east", "west"],
            "expansion": ["East", "West"],
            "english": ["east", "west"],
            "local": ["पूर्वी", "पश्चिम"],
            "conditional": ["e", "w"],
            "evidence": ["LGD 97578", "LGD 97579"],
        }
    )


def bihar(rows):
    data = pd.DataFrame(rows, columns=["id", "english", "local"])
    return parse_qualifiers(
        data.assign(state_code=10, district=207, block=1872), directions()
    )


def test_base_name_cannot_override_direction():
    sec = bihar([(1, "Indrukh E.", "इन्दरुख पूर्वी")])
    lgd = bihar(
        [
            (97579, "Indrukh(West)", "इन्दरुख (पश्चिम)"),
            (97578, "Indrukh(East)", "इन्दरुख (पूर्वी)"),
        ]
    )
    assert propose_qualified(sec, lgd, min_length=5).right_index.tolist() == [97578]
    assert propose_qualified(sec, lgd.iloc[:1], min_length=5).empty
    assert propose_qualified(sec, lgd.assign(block=3), min_length=5).empty


def test_unconfirmed_abbreviations_and_malformed_labels():
    rows = bihar(
        [
            (1, "Indrukh (E)", "INDRUKH (E)"),
            (2, "Indrukh (East)", "इन्दरुख (पश्चिम)"),
            (3, "Indrukh (East", "इन्दरुख पूर्वी"),
            (4, "Indrukh (East) / A", "इन्दरुख पूर्वी"),
            (5, "Indrukh (East)", "INDRUKH (EAST)"),
        ]
    )
    assert rows.status.tolist() == [
        "ambiguous",
        "conflict",
        "one_script",
        "one_script",
        "one_script",
    ]
    assert rows.base_en.eq("").all()
    assert rows.parenthetical.all()
    assert (
        parentheticals(
            pd.DataFrame({"english": ["A (Old) (E)"], "local": [None]})
        ).english_parentheses.item()
        == "Old|E"
    )


def test_numbers_short_names_and_competing_claims():
    left = bihar(
        [(1, "Indrukh 1 East", "इन्दरुख पूर्वी"), (2, "Mor East", "मोर पूर्वी")]
    )
    right = bihar(
        [(3, "Indrukh 2 East", "इन्दरुख पूर्वी"), (4, "More East", "मोर पूर्वी")]
    )
    assert propose_qualified(left, right, min_length=5).empty
    rivals = bihar(
        [(5, "Indrukh East", "इन्दरुख पूर्वी"), (6, "Indruk East", "इन्दरुख पूर्वी")]
    )
    target = bihar([(97578, "Indrukh(East)", "इन्दरुख (पूर्वी)")])
    proposals = propose_qualified(rivals, target, min_length=5)
    assert sorted(proposals.english_edits) == [0, 1]
    assert proposals.contested.all()
    assert propose_qualified(target, rivals, min_length=5).contested.all()


def test_reject_another_state_and_duplicate_vocabulary():
    # Do not carry an abbreviation into a different state.
    label = pd.DataFrame(
        [{"state_code": 29, "english": "Talwad(K)", "local": "TALWAD(K)"}]
    )
    with pytest.raises(ValueError, match="State"):
        parse_qualifiers(label, directions())
    with pytest.raises(ValueError, match="Repeated"):
        parse_qualifiers(
            label.assign(state_code=10), directions().assign(conditional=["E.", "e"])
        )


def test_length_belongs_to_the_changed_word():
    from local_elections.common.council_qualifiers import word_edits

    long = ("Chikhali", "Pa")
    assert word_edits(long, ("Chikhli", "Pa"), min_length=5) == 1
    assert word_edits(long, ("Chikhali", "Ka"), min_length=5) is None
    assert word_edits(long, ("Chikhli", "Ka"), min_length=5) is None
    assert word_edits(long, ("ChikhaliPa",), min_length=5) is None
    assert word_edits(("Chikhali",), ("Chikli",), min_length=5) is None
    assert word_edits(("Chikhali",), ("Chiki",), min_length=5) is None
    assert word_edits(("चिखली",), ("चिखळी",), min_length=5) is None
    assert word_edits(("Wadi",), ("Waadi",), min_length=5) is None
    assert word_edits(("Bu",), ("Bu",), min_length=5) == 0


def test_local_label_and_village_must_not_be_interchangeable():
    from local_elections.tools.expand_council_qualifiers import RULES, expand

    labels = pd.DataFrame(
        [
            ("10", "97147", "Andhratharhi (N)", "आंध्रतारही उत्तर"),
            ("27", "180306", "Bori(N)", "बोरी(नाईक)"),
            ("27", "176230", "Kahakar(Bk)", "कहाकर (खु)"),
        ],
        columns=["state_code", "lgd_gp_code", "english", "local"],
    ).assign(state_name="state", district_name="district", block_name="block")
    maps = pd.DataFrame(
        {
            "lgd_gp_code": "180306",
            "snapshot_date": [f"{year}-01-01" for year in range(2022, 2027)],
            "village_code": "536422",
            "gp_name": "Bori(N)",
            "village_name": "Bori (Naik)",
        }
    )
    rules = pd.read_csv(RULES, dtype=str)
    reviewed = pd.read_csv(RULES.with_name("council_expansions.csv"), dtype=str).query(
        "lgd_gp_code == '180306'"
    )
    pending, _ = expand(labels, rules, maps, reviewed.iloc[:0])
    assert pending.expansion.tolist() == ["North", "", ""]
    assert pending.status.tolist() == ["local_label", "village_lead", "conflict"]
    accepted, _ = expand(labels, rules, maps, reviewed)
    assert accepted.expansion.tolist() == ["North", "Naik", ""]
    with pytest.raises(ValueError, match="changed evidence"):
        expand(labels, rules, maps.iloc[1:], reviewed)
