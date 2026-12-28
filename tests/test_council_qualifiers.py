"""State vocabulary, ambiguity and one-to-one claims on council names."""

import pandas as pd
import pytest

from local_elections.common.council_qualifiers import (
    name_table,
    parentheticals,
    parse_qualifiers,
    propose_abbreviations,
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
    return name_table(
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
    left = bihar([(1, "Indrukh 1 East", "इन्दरुख पूर्वी"), (2, "Mor East", "मोर पूर्वी")])
    right = bihar([(3, "Indrukh 2 East", "इन्दरुख पूर्वी"), (4, "More East", "मोर पूर्वी")])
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
    from local_elections.common.council_linkage import word_edits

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
            "snapshot_date": [
                "2020-04-17",
                "2020-11-28",
                "2021-01-11",
                "2022-02-05",
                "2023-02-28",
                "2024-01-31",
                "2025-01-31",
                "2026-12-08",
            ],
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


def test_saved_expansions_drive_matching(tmp_path):
    from local_elections.common.council_qualifiers import name_table

    labels = pd.DataFrame(
        {
            "id": [94248, 94249, 94250, 181412],
            "english": ["Chamatha-I", "Chamatha-Ii", "Chamatha-Iii", "Chikhali (E)"],
            "local": ["चमथा-१", "चमथा-२", "चमथा-३", "चिखली ई"],
            "state_code": [10, 10, 10, 27],
        }
    )
    table = name_table(labels.astype({"english": "string[pyarrow]"}), directions())
    assert table.expanded_name.tolist() == [
        "Chamatha One",
        "Chamatha Two",
        "Chamatha Three",
        "Chikhali (E)",
    ]
    assert table.section_key.tolist() == ["1", "2", "3", ""]
    assert table.local_section_key.tolist() == ["1", "2", "3", ""]
    assert table.expanded_local.iloc[1] == "चमथा Two"
    assert table.numeric_evidence.tolist() == [True, True, True, False]
    assert table.english.tolist() == labels.english.tolist()
    path = tmp_path / "councils.csv"
    bihar([(1, "Indrukh E.", "इन्दरुख पूर्वी")]).to_csv(path, index=False)
    saved = pd.read_csv(path, dtype=str, keep_default_na=False)
    target = bihar([(97578, "Indrukh(East)", "इन्दरुख (पूर्वी)")]).astype(str)
    assert saved.expanded_name.item() == "Indrukh East"
    assert len(propose_qualified(saved, target, min_length=5)) == 1
    assert propose_qualified(
        saved.assign(expanded_name="Different East"), target, min_length=5
    ).empty


def test_unqualified_comparison_keeps_competitors_and_markers():
    left = bihar(
        [
            (1, "Kharabi", "खरबी"),
            (2, "Kharbi", "खरबी"),
            (3, "A. Kodur", "कोडुर"),
            (4, "Kairu 2", "कैरू २"),
        ]
    )
    right = bihar(
        [(10, "Kharbi", "खरबी"), (11, "B. Kodur", "कोडुर"), (12, "Kairu 3", "कैरू ३")]
    )
    assert propose_qualified(left, right, min_length=5).empty
    pairs = propose_qualified(left, right, min_length=5, include_plain=True)
    assert set(pairs.left_index) == {1, 2}
    assert set(pairs.right_index) == {10}
    assert pairs.contested.all()
    assert propose_qualified(
        left.iloc[:1], right.assign(expanded_local=""), min_length=5, include_plain=True
    ).empty


def test_prefix_direction_and_competing_expansions_even_without_translation():
    full = bihar([(1, "Rampur Kalika", "रामपुर कालिका")])
    short = bihar([(2, "Rampur (Ka)", "रामपुर का")])
    pair = propose_abbreviations(short, full).iloc[0]
    assert (pair.full_side, pair.expansion, pair.local_expansion) == (
        "right",
        "kalika",
        "कालिका",
    )
    assert not pair.contested
    for rival in ["Rampur Kashi", "Rampur Ka"]:
        both = pd.concat([full, bihar([(3, rival, "")])])
        checked = propose_abbreviations(both, short).iloc[0]
        assert checked.contested
        assert checked.right_choices == "1|3"
        assert propose_abbreviations(short, both).iloc[0].left_choices == "1|3"
    assert propose_abbreviations(short, full.assign(block="outside")).empty


def test_short_tokens_need_both_scripts_and_intact_sections():
    full = bihar([(1, "Rampur Kalika", "रामपुर कालिका")])
    for en, local in [
        ("Rampur K", "रामपुर ख"),
        ("Rampur K", "Rampur K"),
        ("Rampur J", "रामपुर का"),
        ("Rampur K", "रामपुर कालिका"),
        ("Rampur K", "रामपुरका"),
        ("Rampura K", "रामपुर का"),
    ]:
        assert propose_abbreviations(full, bihar([(2, en, local)])).empty
    assert (
        propose_abbreviations(
            full, bihar([(2, "Rampura Ka", "रामपुर का")])
        ).english_edits.item()
        == 1
    )
    numeral = bihar([(2, "Rampur I", "रामपुर इ")])
    assert propose_abbreviations(
        numeral, bihar([(3, "Rampur Ijara", "रामपुर इजारा")])
    ).empty
    assert propose_abbreviations(
        full.assign(english="Rampur 2 Kalika", local="रामपुर २ कालिका"),
        bihar([(2, "Rampur 1 Ka", "रामपुर १ का")]),
    ).empty
    with pytest.raises(ValueError, match="one row"):
        propose_abbreviations(pd.concat([full, full]), numeral)


def test_prefix_never_hides_an_embedded_ward_number():
    full = bihar([(1, "Rampur2 Kalika", "रामपुर कालिका")])
    short = bihar([(2, "Rampur3 Ka", "रामपुर का")])
    assert propose_abbreviations(full, short).empty


def test_qualified_labels_cannot_lose_local_section_numbers():
    # Identical expanded strings cannot override contradictory printed digits.
    a = bihar([(1, "Indrukh 2 East", "इन्दरुख १ पूर्वी")])
    b = bihar([(2, "Indrukh 2 East", "इन्दरुख १ पूर्वी")])
    assert a.status.item() == "confirmed"
    assert propose_qualified(a, b, min_length=5).empty
