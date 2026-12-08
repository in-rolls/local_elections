"""Rajasthan, from ``local_elections_rajasthan``.

The sibling contains complementary rural sources. Four standardized
sarpanch panels cover the 2005, 2010, 2015 and 2020 reservation cycles. The
2005 and 2010 Panchayat Samiti and Zila Parishad result books supply every
block- and district-member ward with its seat reservation and elected member.
A separate Rajasthan SEC scrape records sarpanch candidates, sarpanch results,
ward winners and nomination summaries for 2020--2022; the sibling releases
each scrape file as a table with the publisher's columns unchanged.

The 2020 reservation roster has 11,314 rows. The general-election scrape names
11,310 contests; four roster seats have no scraped contest. Those four are kept
as roster-only seats rather than discarded. Conversely, thirteen by-election
contests have candidates but no winner row. They remain candidate-derived seats
with a blank winner. No fuzzy linkage is used: all 11,432 published winners
match a candidate contest and candidate name on normalized exact keys.

The sibling links sarpanch seats across consecutive elections from reviewed
pair-by-pair crosswalks. Those links name a seat by its row in the year's
sarpanch table. A 2020 link names a roster row, and is carried only where that
row's district, panchayat and reservation label identify one general-election
contest.

The candidate scrape includes mobile numbers and email addresses. Those are
deliberately excluded under the pooled corpus's contact-data policy; the
candidate's non-contact attributes are retained.
"""

import collections
import hashlib
import pathlib
import re

import pyarrow.parquet as pq

from local_elections.common import normalize
from local_elections.common.normalize import label
from local_elections.common.runlog import get_logger

REPO = "local_elections_rajasthan"
URL = "https://github.com/in-rolls/local_elections_rajasthan"
STATE = "Rajasthan"

LOGGER = get_logger(__name__)

SEAT_FILES = {
    "2005": "data/release/2005/sarpanch_results.parquet",
    "2010": "data/release/2010/sarpanch_results.parquet",
    "2015": "data/release/2015/sarpanch_results.parquet",
    "2020": "data/release/2020/sarpanch_reservations.parquet",
}

# The sibling's reviewed district and samiti spellings, by sarpanch-table row.
STANDARD_FILE = "data/release/sarpanch_source_records.parquet"
# The sibling's LGD code for each sarpanch-table row.
LGD_FILE = "data/release/linkage/sarpanch_lgd.parquet"
# The sibling's own key for each 2020 general-election contest.
EVENT_FILE = "data/release/2020/sarpanch_winner_events.parquet"
CONTESTING_FILE = "data/release/sarpanch_candidates.parquet"
WINNER_FILE = "data/release/sarpanch_winners.parquet"
WARD_FILE = "data/release/ward_member_winners.parquet"
NOMINATION_FILE = "data/release/nomination_stats.parquet"
BLOCK_MEMBER_FILES = {
    "2005": "data/release/2005/panchayat_samiti_results.parquet",
    "2010": "data/release/2010/panchayat_samiti_results.parquet",
}
ZP_MEMBER_FILES = {
    "2005": "data/release/2005/zila_parishad_results.parquet",
    "2010": "data/release/2010/zila_parishad_results.parquet",
}

# The sibling's sarpanch links, one table per pair of consecutive elections.
LINKS = {
    ("2005", "2010"): "data/release/linkage/sarpanch_2005_2010.parquet",
    ("2010", "2015"): "data/release/linkage/sarpanch_2010_2015.parquet",
    ("2020", "2026"): "data/release/linkage/sarpanch_2020_2026.parquet",
    ("2015", "2020"): "data/release/linkage/sarpanch_2015_2020.parquet",
}

DECLARED = {
    **{"2005": 9178, "2010": 9166, "2015": 9862, "2020": 11314},
    CONTESTING_FILE: 68202,
    WINNER_FILE: 11432,
    WARD_FILE: 110296,
    NOMINATION_FILE: 13473,
    "data/release/2005/panchayat_samiti_results.parquet": 5257,
    "data/release/2010/panchayat_samiti_results.parquet": 5273,
    "data/release/2005/zila_parishad_results.parquet": 1008,
    "data/release/2010/zila_parishad_results.parquet": 1013,
}

DECLARED_UNITS = {
    ("gp_head", "2026"): 14199,
    ("block_member", "2026"): 7522,
    ("zp_member", "2026"): 1271,
    ("gp_head", "2005"): 9178,
    ("gp_head", "2010"): 9166,
    ("gp_head", "2015"): 9862,
    ("gp_head", "2020"): 11304,
    ("gp_head", "2021"): 89,
    ("gp_head", "2022"): 56,
    ("gp_ward", "2020"): 108197,
    ("gp_ward", "2021"): 1373,
    ("gp_ward", "2022"): 726,
    ("block_member", "2005"): 5257,
    ("block_member", "2010"): 5273,
    ("zp_member", "2005"): 1008,
    ("zp_member", "2010"): 1013,
}

NOMINATION_UNITS = {"2020": 11310, "2021": 1304, "2022": 859}

CASTE = {"GEN": "NONE", "SC": "SC", "ST": "ST", "OBC": "BC"}
YEAR = re.compile(r"(20\d{2})")


def blank(value):
    text = "" if value is None else str(value).strip()
    return "" if text.lower() in {"", "nan", "none", "null"} else text


def integer(value):
    text = blank(value)
    if not text:
        return ""
    try:
        number = float(text)
    except ValueError:
        return text
    return str(int(number)) if number.is_integer() else text


def event_year(row):
    got = YEAR.search(blank(row.get("election_duration")))
    if not got:
        raise SystemExit(f"{REPO}: no election year in {row.get('ElectionDuration')!r}")
    return got.group(1)


def place(value):
    return blank(value).replace(" PANCHAYAT SAMITI", "").strip()


def normalized(value):
    return "".join(
        character for character in place(value).casefold() if character.isalnum()
    )


def event_key(row, gp_field):
    return (
        blank(row.get("election_type")),
        blank(row.get("election_duration")),
        normalized(row.get("district")),
        normalized(row.get("panchayat_samiti")),
        normalized(row.get(gp_field)),
    )


def roster_key(row):
    local = blank(row.get("reserved_raw")).upper()
    local = normalized(local).replace("GENERAL", "GEN").replace("WOMAN", "W")
    return (
        normalized(row.get("district_raw")),
        normalized(row.get("gp_raw")),
        local,
    )


def result_roster_key(row):
    local = normalized(row.get("reserved_raw"))
    local = local.replace("GENERAL", "GEN").replace("WOMAN", "W")
    return (
        normalized(row.get("district")),
        normalized(row.get("gram_panchayat")),
        local,
    )


def reservation(category):
    local = blank(category)
    caste = normalize.caste_of(local)
    woman = normalize.woman_of(local)
    if caste is None or woman is None:
        raise SystemExit(f"{REPO}: unrecognized reservation label {local!r}")
    return {
        "caste_reservation": caste,
        "caste_reservation_local": local,
        "woman_reserved": int(woman),
        "gender_stated": 1,
        "reservation": label(caste, woman == 1),
        "reservation_raw": local,
    }


def read_table(root, relative, expected):
    """A released table as text rows, the publisher's columns unchanged."""
    path = pathlib.Path(root) / relative
    if not path.exists():
        return []
    rows = [
        {k: "" if v is None else v for k, v in r.items()}
        for r in pq.read_table(path).to_pylist()
    ]
    if len(rows) != expected:
        raise SystemExit(
            f"{REPO}: {relative} holds {len(rows):,} records, "
            f"{expected:,} declared - the sibling changed"
        )
    LOGGER.info(
        "Rajasthan source loaded",
        extra={
            "event": "adapter_source_loaded",
            "state": STATE,
            "source_path": relative,
            "records": len(rows),
        },
    )
    return rows


def check_units(tier, year, rows):
    expected = DECLARED_UNITS[(tier, year)]
    if len(rows) != expected:
        raise SystemExit(
            f"{REPO}: {year} {tier} produces {len(rows):,} seats, "
            f"{expected:,} declared - the seat key changed"
        )


def standard_names(root):
    """Standardized district, samiti and panchayat of each sarpanch-table row,
    and the panchayat's LGD code where the sibling gives the row one.
    """
    root = pathlib.Path(root)
    codes = {
        r["source_id"]: str(int(r["lgd_gp_code"]))
        for r in pq.read_table(
            root / LGD_FILE, columns=["source_id", "lgd_gp_code"]
        ).to_pylist()
    }
    table = pq.read_table(
        root / STANDARD_FILE,
        columns=["source_id", "district_std", "samiti_std", "gp_std"],
    )
    return {
        r["source_id"]: {
            "district_standardized": blank(r["district_std"]),
            "block_standardized": blank(r["samiti_std"]),
            "gram_panchayat_standardized": blank(r["gp_std"]),
            "source_record_id": r["source_id"],
            "lgd_gp_code": codes.get(r["source_id"], ""),
        }
        for r in table.to_pylist()
    }


def old_panel_slices(root):
    try:
        import pandas
    except ImportError:
        raise SystemExit(
            f"{REPO}: pandas is required to read its parquet panels"
        ) from None

    root = pathlib.Path(root)
    standard = standard_names(root)
    for year, relative in sorted(SEAT_FILES.items()):
        if year == "2020":
            continue
        path = root / relative
        if not path.exists():
            continue
        frame = pandas.read_parquet(path)
        if len(frame) != DECLARED[year]:
            raise SystemExit(
                f"{REPO}: {year} holds {len(frame):,} rows, "
                f"{DECLARED[year]:,} declared - the sibling changed"
            )
        rows = [
            old_panel_row(record, year, relative, number, standard)
            for number, record in enumerate(frame.to_dict("records"), 1)
        ]
        check_units("gp_head", year, rows)
        yield {
            "dataset_id": f"rajasthan/gp_head/{year}",
            "state": STATE,
            "rows": rows,
            "provenance_level": "dataset",
            "unit_of_observation": "seat",
        }


# The sibling's 2015 sarpanch sex is not a source field: its README says the
# coding "was inferred from candidate names and manually reviewed". So it is
# carried as a name-based value under its own name, never as a recorded sex.
MANUAL_2015_METHOD = (
    "manual coding of the winner's name, reviewed (local_elections_rajasthan "
    "data/manual/sarpanch/sarpanch_2015_manual_sex.csv)"
)


def panel_winner_sex(winner_female, year):
    if not winner_female:
        return {}
    if str(year) == "2015":
        return {
            "winner_female_probability_from_name": winner_female,
            "winner_female_probability_method": MANUAL_2015_METHOD,
        }
    # 2005 and 2010 read the source's own sex column into this 0/1 flag.
    return {
        "winner_gender": "female" if winner_female == "1" else "male",
        "winner_gender_raw": f"winner_female={winner_female}",
        "winner_gender_basis": "seat_record",
    }


def source_id(year, number):
    """The sibling's name for a row of a year's sarpanch table."""
    return f"source_{year}:{number}"


def old_panel_row(record, year, relative, number, standard):
    local = blank(record.get("reserved_caste")).upper()
    caste = CASTE.get(local)
    if local and caste is None:
        raise SystemExit(f"{REPO}: {year} has unknown caste label {local!r}")
    woman = integer(record.get("reserved_woman")) if caste else ""
    winner_female = integer(record.get("winner_woman"))
    return {
        "state": STATE,
        "year": year,
        "tier": "gp_head",
        "tier_local": "sarpanch",
        "district": blank(record.get("district_raw")),
        "block": blank(record.get("samiti_raw")),
        # The sibling's cross-year standardization is useful for linkage but
        # is not an identifier: in 2005 it maps distinct printed GPs such as
        # DAULATPURA-I and DAULATPURA-II onto one name. The printed value is
        # therefore authoritative for seat identity, while the standardized
        # value remains available as a non-key auxiliary field.
        "gram_panchayat": blank(record.get("gp_raw")) or blank(record.get("gp_std")),
        **standard[source_id(year, number)],
        "ward_no": "",
        "caste_reservation": caste or "",
        "caste_reservation_local": local,
        "woman_reserved": woman,
        "gender_stated": 1 if caste else 0,
        "reservation": label(caste, woman == "1") if caste else "",
        "reservation_raw": blank(record.get("reserved_raw")),
        "winner": blank(record.get("winner_name")),
        "winner_basis": "published" if blank(record.get("winner_name")) else "",
        **panel_winner_sex(winner_female, year),
        "script": "latin",
        "source_path": relative,
        "source_page": "",
        "source_locator": source_id(year, number),
    }


def block_member_slices(root):
    try:
        import pandas
    except ImportError:
        raise SystemExit(
            f"{REPO}: pandas is required to read its parquet panels"
        ) from None

    root = pathlib.Path(root)
    for year, relative in sorted(BLOCK_MEMBER_FILES.items()):
        path = root / relative
        if not path.exists():
            continue
        frame = pandas.read_parquet(path)
        if len(frame) != DECLARED[relative]:
            raise SystemExit(
                f"{REPO}: {relative} holds {len(frame):,} rows, "
                f"{DECLARED[relative]:,} declared - the sibling changed"
            )
        rows = [
            block_member_row(record, year, relative)
            for record in frame.to_dict("records")
        ]
        check_units("block_member", year, rows)
        LOGGER.info(
            "Rajasthan source loaded",
            extra={
                "event": "adapter_source_loaded",
                "state": STATE,
                "source_path": relative,
                "records": len(rows),
            },
        )
        yield {
            "dataset_id": f"rajasthan/block_member/{year}",
            "state": STATE,
            "rows": rows,
            "provenance_level": "row",
            "unit_of_observation": "seat",
        }


def block_member_row(record, year, relative):
    local = blank(record.get("reserved_caste")).upper()
    caste = CASTE.get(local)
    if caste is None:
        raise SystemExit(f"{REPO}: {year} block member has unknown caste {local!r}")
    filled = integer(record.get("seat_filled")) != "0"
    winner_local = blank(record.get("winner_caste")).upper()
    winner_caste = CASTE.get(winner_local)
    if filled and winner_caste is None:
        raise SystemExit(
            f"{REPO}: {year} block member has unknown winner caste {winner_local!r}"
        )
    woman = integer(record.get("reserved_woman"))
    category_sex_agree = integer(record.get("winner_caste_woman_agree"))
    return {
        "state": STATE,
        "year": year,
        "tier": "block_member",
        "tier_local": "panchayat_samiti_member",
        "district": blank(record.get("district_raw")),
        "block": blank(record.get("samiti_raw")),
        "seat_no": integer(record.get("ward_no")),
        "ward_no_raw": integer(record.get("ward_no_raw")),
        "ward_no_inferred": integer(record.get("ward_no_inferred")),
        "listing_scope": "all_seats",
        "caste_reservation": caste,
        "caste_reservation_local": blank(record.get("reserved_raw")),
        "woman_reserved": woman,
        "gender_stated": 1,
        "reservation": label(caste, woman == "1"),
        "reservation_raw": blank(record.get("reserved_raw")),
        "winner": blank(record.get("winner_name")),
        "winner_basis": "published" if blank(record.get("winner_name")) else "",
        # The result books print the winner's sex; the cell is kept as read.
        "winner_gender_raw": blank(record.get("winner_woman_raw")),
        "winner_gender_basis": "seat_record"
        if blank(record.get("winner_woman_raw"))
        else "",
        "winner_caste": winner_caste or "",
        "winner_category_raw": blank(record.get("winner_caste_raw")),
        "winner_category": blank(record.get("winner_caste_code")),
        "winner_category_sex_agree": category_sex_agree,
        "party": blank(record.get("party")) or blank(record.get("party_raw")),
        "party_local": blank(record.get("party_raw")),
        "winner_votes": integer(record.get("votes_secured")),
        "margin": integer(record.get("margin")),
        "unopposed": integer(record.get("elected_uncontested")),
        "vacant": 0 if filled else 1,
        "winner_name_missing": integer(record.get("winner_name_missing")),
        "reservation_body_control_agree": integer(
            record.get("reserved_body_control_agree")
        ),
        "margin_below_votes": integer(record.get("margin_below_votes")),
        "script": "latin",
        "source_path": blank(record.get("source_path")) or relative,
        "source_page": integer(record.get("source_page")),
    }


def zp_member_slices(root):
    try:
        import pandas
    except ImportError:
        raise SystemExit(
            f"{REPO}: pandas is required to read its parquet panels"
        ) from None

    root = pathlib.Path(root)
    for year, relative in sorted(ZP_MEMBER_FILES.items()):
        path = root / relative
        if not path.exists():
            continue
        frame = pandas.read_parquet(path)
        if len(frame) != DECLARED[relative]:
            raise SystemExit(
                f"{REPO}: {relative} holds {len(frame):,} rows, "
                f"{DECLARED[relative]:,} declared - the sibling changed"
            )
        rows = [
            zp_member_row(record, year, relative) for record in frame.to_dict("records")
        ]
        check_units("zp_member", year, rows)
        LOGGER.info(
            "Rajasthan source loaded",
            extra={
                "event": "adapter_source_loaded",
                "state": STATE,
                "source_path": relative,
                "records": len(rows),
            },
        )
        yield {
            "dataset_id": f"rajasthan/zp_member/{year}",
            "state": STATE,
            "rows": rows,
            "provenance_level": "row",
            "unit_of_observation": "seat",
        }


def zp_member_row(record, year, relative):
    local = blank(record.get("reserved_caste")).upper()
    caste = CASTE.get(local)
    if caste is None:
        raise SystemExit(f"{REPO}: {year} ZP member has unknown caste {local!r}")
    filled = integer(record.get("seat_filled")) != "0"
    winner_local = blank(record.get("winner_caste")).upper()
    winner_caste = CASTE.get(winner_local)
    if filled and winner_caste is None:
        raise SystemExit(
            f"{REPO}: {year} ZP member has unknown winner caste {winner_local!r}"
        )
    woman = integer(record.get("reserved_woman"))
    return {
        "state": STATE,
        "year": year,
        "tier": "zp_member",
        "tier_local": "zila_parishad_member",
        "district": blank(record.get("district")) or blank(record.get("district_raw")),
        "district_raw": blank(record.get("district_raw")),
        "district_inferred": integer(record.get("district_inferred")),
        "seat_no": integer(record.get("ward_no")),
        "ward_no_raw": integer(record.get("ward_no_raw")),
        "ward_no_inferred": integer(record.get("ward_no_inferred")),
        "listing_scope": "all_seats",
        "caste_reservation": caste,
        "caste_reservation_local": blank(record.get("reserved_raw")),
        "woman_reserved": woman,
        "gender_stated": 1,
        "reservation": label(caste, woman == "1"),
        "reservation_raw": blank(record.get("reserved_raw")),
        "winner": blank(record.get("winner_name")),
        "winner_basis": "published" if blank(record.get("winner_name")) else "",
        # The result books print the winner's sex; the cell is kept as read.
        "winner_gender_raw": blank(record.get("winner_woman_raw")),
        "winner_gender_basis": "seat_record"
        if blank(record.get("winner_woman_raw"))
        else "",
        "winner_caste": winner_caste or "",
        "winner_category_raw": blank(record.get("winner_caste_raw")),
        "winner_category": blank(record.get("winner_caste_code")),
        "winner_category_sex_agree": integer(record.get("winner_caste_woman_agree")),
        "party": blank(record.get("party")) or blank(record.get("party_raw")),
        "party_local": blank(record.get("party_raw")),
        "winner_votes": integer(record.get("votes_secured")),
        "margin": integer(record.get("margin")),
        "unopposed": integer(record.get("elected_uncontested")),
        "unopposed_inferred": integer(record.get("uncontested_inferred")),
        "vacant": 0 if filled else 1,
        "margin_below_votes": integer(record.get("margin_below_votes")),
        "script": "latin",
        "source_path": blank(record.get("source_path")) or relative,
        "source_page": integer(record.get("source_page")),
    }


def candidate_member(row, winner=None, winner_matches=0, runner_matches=0):
    name = blank(row.get("candidate_name"))
    winner_name = blank((winner or {}).get("winner_name"))
    runner_name = blank((winner or {}).get("runner_up_name"))
    matches_winner = bool(winner_name and normalized(name) == normalized(winner_name))
    matches_runner = bool(runner_name and normalized(name) == normalized(runner_name))
    is_winner = matches_winner and winner_matches == 1
    is_runner = matches_runner and runner_matches == 1
    gender = blank(row.get("candidate_woman_raw"))
    return {
        "candidate_no": integer(row.get("candidate_serial_no")),
        "candidate_name": name,
        "relation_name": blank(row.get("candidate_relation_name")),
        "candidate_gender": gender,
        # O(ther) is neither: blank, as docs/naming.md has it
        "candidate_woman": 1 if gender == "F" else 0 if gender == "M" else "",
        "candidate_age": integer(row.get("candidate_age")),
        "candidate_caste": blank(row.get("candidate_caste_raw")),
        "candidate_education": blank(row.get("candidate_education")),
        "candidate_marital_status": blank(row.get("candidate_marital_status")),
        "candidate_occupation": blank(row.get("candidate_occupation")),
        "candidate_total_assets": integer(row.get("candidate_assets_inr")),
        "candidate_children_before_1995_11_27": integer(
            row.get("candidate_children_before_1995_11_27")
        ),
        "candidate_children_after_1995_11_27": integer(
            row.get("candidate_children_from_1995_11_28")
        ),
        "party": "",
        "votes": (
            integer((winner or {}).get("winner_votes"))
            if is_winner
            else integer((winner or {}).get("runner_up_votes"))
            if is_runner
            else ""
        ),
        "candidate_rank": 1 if is_winner else 2 if is_runner else "",
        "elected": (
            1
            if is_winner
            else ""
            if matches_winner and winner_matches > 1
            else 0
            if winner
            else ""
        ),
        "result": "winner" if is_winner else "runner_up" if is_runner else "",
    }


def nomination_fields(row):
    if not row:
        return {}
    return {
        "nominations_filed": integer(row.get("nominations_filled")),
        "nomination_candidates": integer(row.get("nominated_candidates")),
        "validly_nominated_candidates": integer(row.get("valid_candidates")),
        "withdrawals": integer(row.get("withdrawals")),
        "nominated_unopposed": integer(row.get("unopposed")),
        "contestants": integer(row.get("contestants")),
        "nomination_source_path": NOMINATION_FILE,
    }


def head_row(candidate_rows, winner, nomination):
    first = candidate_rows[0]
    candidate_names = collections.Counter(
        normalized(row.get("candidate_name")) for row in candidate_rows
    )
    winner_matches = candidate_names[normalized((winner or {}).get("winner_name"))]
    runner_matches = candidate_names[normalized((winner or {}).get("runner_up_name"))]
    got = {
        "state": STATE,
        "year": event_year(first),
        "tier": "gp_head",
        "tier_local": "sarpanch",
        "district": blank(first.get("district")),
        "block": place(first.get("panchayat_samiti")),
        "gp_no": integer(first.get("gp_no")),
        "gram_panchayat": blank(first.get("gram_panchayat")),
        "ward_no": "",
        "listing_scope": "all_seats",
        "winner": blank((winner or {}).get("winner_name")),
        "winner_basis": "published" if winner else "",
        "votes": integer((winner or {}).get("winner_votes")),
        "runner_up": blank((winner or {}).get("runner_up_name")),
        "runner_up_votes": integer((winner or {}).get("runner_up_votes")),
        "unopposed": (
            1
            if blank((winner or {}).get("unopposed")).upper() == "YES"
            else 0
            if winner
            else ""
        ),
        "script": "latin",
        "source_path": CONTESTING_FILE,
        "source_page": "",
        "result_source_path": WINNER_FILE if winner else "",
        "election_type": blank(first.get("election_type")),
        "election_duration": blank(first.get("election_duration")),
        "seat_members": [
            candidate_member(row, winner, winner_matches, runner_matches)
            for row in candidate_rows
        ],
        "seat_candidates": len(candidate_rows),
        "winner_candidate_ambiguous": int(winner_matches > 1),
    }
    # Where the two sheets print different labels, the reservation roster
    # agrees with the result sheet in every contest it can be checked against.
    printed = blank(first.get("reserved_raw"))
    stated = blank((winner or {}).get("reserved_raw")) or printed
    got.update(reservation(stated))
    if normalized(printed) != normalized(stated):
        got["reserved_raw_from_candidates"] = printed
    got.update(nomination_fields(nomination))
    if winner:
        winner_votes = integer(winner.get("winner_votes"))
        runner_votes = integer(winner.get("runner_up_votes"))
        unopposed = blank(winner.get("unopposed")).upper() == "YES"
        if winner_votes and runner_votes and not unopposed:
            got["margin"] = int(winner_votes) - int(runner_votes)
        got.update(
            {
                "total_candidates_stated": integer(winner.get("contesting_candidates")),
                "electorate": integer(winner.get("electors")),
                "votes_polled": integer(winner.get("votes_polled")),
                "rejected_votes": integer(winner.get("votes_rejected")),
                "valid_votes": integer(winner.get("votes_valid")),
                "poll_percentage": blank(winner.get("turnout_pct")),
                "nota_votes": integer(winner.get("votes_nota")),
                "tendered_votes": integer(winner.get("votes_tendered")),
                "winner_pledge_url": blank(winner.get("winner_affidavit_url")),
            }
        )
        winning_member = next(
            (
                member
                for member in got["seat_members"]
                if member.get("result") == "winner"
            ),
            {},
        )
        winner_gender_raw = winning_member.get("candidate_gender", "")
        if not winner_gender_raw and winner_matches > 1:
            # Ambiguous winner names still fix winner sex when every matching
            # candidate shares the same recorded gender; person fields stay blank.
            matched_genders = {
                member.get("candidate_gender", "")
                for member in got["seat_members"]
                if normalized(member.get("candidate_name")) == normalized(got["winner"])
            }
            if len(matched_genders) == 1:
                winner_gender_raw = next(iter(matched_genders))
        got.update(
            {
                "winner_gender_raw": winner_gender_raw,
                "winner_gender_basis": "winning_candidate_record"
                if winner_gender_raw
                else "",
                "winner_caste": winning_member.get("candidate_caste", ""),
                "winner_age": winning_member.get("candidate_age", ""),
                "winner_education": winning_member.get("candidate_education", ""),
                "winner_occupation": winning_member.get("candidate_occupation", ""),
                "winner_marital_status": winning_member.get(
                    "candidate_marital_status", ""
                ),
                "relation_name": winning_member.get("relation_name", ""),
            }
        )
    return got


def roster(root):
    try:
        import pandas
    except ImportError:
        raise SystemExit(
            f"{REPO}: pandas is required to read its parquet panels"
        ) from None

    frame = pandas.read_parquet(pathlib.Path(root) / SEAT_FILES["2020"])
    if len(frame) != DECLARED["2020"]:
        raise SystemExit(
            f"{REPO}: 2020 holds {len(frame):,} rows, {DECLARED['2020']:,} declared"
        )
    return frame.to_dict("records")


def general(result_rows):
    return [
        row for row in result_rows if row.get("election_type") == "General Election"
    ]


def roster_only_rows(root, result_rows):
    relative = SEAT_FILES["2020"]
    standard = standard_names(root)
    available = collections.Counter(
        result_roster_key(row) for row in general(result_rows)
    )
    out = []
    for number, record in enumerate(roster(root), 1):
        key = roster_key(record)
        if available[key]:
            available[key] -= 1
            continue
        row = old_panel_row(record, "2020", relative, number, standard)
        row["unit_of_observation"] = "seat"
        out.append(row)
    if sum(available.values()):
        raise SystemExit(
            f"{REPO}: result rows exist outside the 2020 reservation roster"
        )
    if len(out) != 4:
        raise SystemExit(
            f"{REPO}: 2020 roster has {len(out):,} result-free rows, 4 declared"
        )
    return out


def roster_contests(root, result_rows):
    """Roster rows that one general-election contest answers to, by the
    contest's roster key. District, panchayat and reservation label repeat, so
    a key shared by two roster rows or two contests names neither; the samiti
    then separates them where both sheets spell it alike.
    """
    numbers = collections.defaultdict(list)
    for number, record in enumerate(roster(root), 1):
        key = roster_key(record)
        numbers[key].append(number)
        numbers[(*key, normalized(record.get("samiti_raw")))].append(number)
    contests = collections.Counter()
    for row in general(result_rows):
        key = result_roster_key(row)
        contests[key] += 1
        contests[(*key, normalized(row.get("panchayat_samiti")))] += 1
    return {
        key: source_id("2020", found[0])
        for key, found in numbers.items()
        if len(found) == 1 and contests[key] == 1
    }


def contest_locator(located, row):
    """The roster row a general-election result row answers to, if one."""
    key = result_roster_key(row)
    return located.get(key) or located.get(
        (*key, normalized(row.get("panchayat_samiti"))), ""
    )


def contest_keys(root):
    """The sibling's contest key, by the result row's position in its table."""
    table = pq.read_table(
        pathlib.Path(root) / EVENT_FILE, columns=["winner_source_row", "event_key"]
    )
    return {r["winner_source_row"]: blank(r["event_key"]) for r in table.to_pylist()}


def head_slices(root, candidates, winners, nominations):
    winner_by_key = {event_key(row, "gram_panchayat"): row for row in winners}
    keys = contest_keys(root)
    sibling_key = {
        event_key(row, "gram_panchayat"): keys.get(number, "")
        for number, row in enumerate(winners, 1)
    }
    if len(winner_by_key) != len(winners):
        raise SystemExit(f"{REPO}: winner event key is not unique")
    nomination_by_key = {event_key(row, "gram_panchayat"): row for row in nominations}
    if len(nomination_by_key) != len(nominations):
        raise SystemExit(f"{REPO}: nomination event key is not unique")

    grouped = collections.OrderedDict()
    for row in candidates:
        grouped.setdefault(event_key(row, "gram_panchayat"), []).append(row)
    if len(grouped) != 11445:
        raise SystemExit(
            f"{REPO}: candidates identify {len(grouped):,} contests, 11,445 declared"
        )
    missing_candidates = set(winner_by_key) - set(grouped)
    if missing_candidates:
        raise SystemExit(
            f"{REPO}: {len(missing_candidates):,} winner contests have no candidates"
        )

    located = roster_contests(root, winners)
    standard = standard_names(root)
    by_year = collections.defaultdict(list)
    for key, members in grouped.items():
        winner = winner_by_key.get(key)
        row = head_row(members, winner, nomination_by_key.get(key))
        if sibling_key.get(key):
            row["source_event_key"] = sibling_key[key]
        if winner and winner.get("election_type") == "General Election":
            row["source_locator"] = contest_locator(located, winner)
            row.update(standard.get(row["source_locator"], {}))
        by_year[row["year"]].append(row)
    for row in roster_only_rows(root, winners):
        by_year["2020"].append(row)

    for year, rows in sorted(by_year.items()):
        check_units("gp_head", year, rows)
        yield {
            "dataset_id": f"rajasthan/gp_head/{year}",
            "state": STATE,
            "rows": rows,
            "provenance_level": "dataset",
            "unit_of_observation": "seat_from_candidates",
        }


def ward_row(row):
    winner = blank(row.get("winner_name"))
    winner_category = blank(row.get("winner_caste_raw"))
    got = {
        "state": STATE,
        "year": event_year(row),
        "tier": "gp_ward",
        "tier_local": "panch",
        "district": blank(row.get("district")),
        "block": place(row.get("panchayat_samiti")),
        "gp_no": integer(row.get("gp_no")),
        "gram_panchayat": blank(row.get("gram_panchayat")),
        "ward_no": integer(row.get("ward_no")),
        "ward_name": blank(row.get("village")),
        "listing_scope": "all_seats",
        "winner": winner,
        "winner_basis": "published" if winner else "",
        "votes": integer(row.get("winner_votes")),
        "runner_up_votes": (
            ""
            if blank(row.get("unopposed")).upper() == "YES"
            else integer(row.get("loser_votes"))
        ),
        "unopposed": 1 if blank(row.get("unopposed")).upper() == "YES" else 0,
        "vacant": int(not winner),
        "winner_caste": winner_category if winner else "",
        # The winner's category names women ("OBC (Woman)"), so a woman's
        # category is a record of her sex. A plain category is not a record of
        # a man's: 6,307 winners of women-only wards carry one.
        **(
            {
                "winner_gender": "female",
                "winner_gender_raw": winner_category,
                "winner_gender_basis": "winner_category_record",
            }
            if winner and normalize.woman_of(winner_category) == 1
            else {}
        ),
        "winner_category_raw": winner_category,
        "electorate": integer(row.get("electors")),
        "votes_polled": integer(row.get("votes_polled")),
        "poll_percentage": blank(row.get("turnout_pct")),
        "result_remark": blank(row.get("remark")),
        "election_type": blank(row.get("election_type")),
        "election_duration": blank(row.get("election_duration")),
        "script": "latin",
        "source_path": WARD_FILE,
        "source_page": "",
    }
    got.update(reservation(row.get("reserved_raw")))
    winner_votes = integer(row.get("winner_votes"))
    runner_votes = integer(row.get("loser_votes"))
    if winner_votes and runner_votes and not got["unopposed"]:
        got["margin"] = int(winner_votes) - int(runner_votes)
    return got


def ward_slices(rows):
    by_year = collections.defaultdict(list)
    seen = set()
    for raw in rows:
        key = (*event_key(raw, "gram_panchayat"), integer(raw.get("ward_no")))
        if key in seen:
            raise SystemExit(f"{REPO}: duplicate ward event key {key!r}")
        seen.add(key)
        row = ward_row(raw)
        by_year[row["year"]].append(row)
    for year, subset in sorted(by_year.items()):
        check_units("gp_ward", year, subset)
        yield {
            "dataset_id": f"rajasthan/gp_ward/{year}",
            "state": STATE,
            "rows": subset,
            "provenance_level": "dataset",
            "unit_of_observation": "seat",
        }


RESULT_2026 = "data/release/2026/"
PARTY_REPORTS = ("council_party_report_rows", "council_party_counts")


def result_slices_2026(root):
    """Winners in the November snapshot, including two deferred-district wards."""
    groups = collections.defaultdict(list)
    for relative, tier in (
        ("sarpanch_winners", "gp_head"),
        ("council_ward_results", None),
    ):
        path = pathlib.Path(root) / RESULT_2026
        records = pq.read_table(path / f"{relative}.parquet").to_pylist()
        bodies = {}
        if tier is None:
            bodies = {
                row["body_key"]: row
                for row in pq.read_table(path / "council_bodies.parquet").to_pylist()
            }
        for record in records:
            village = tier == "gp_head"
            body = {} if village else bodies[record["body_key"]]
            office = (
                tier
                if village
                else (
                    "block_member"
                    if body["office"] == "panchayat_samiti"
                    else "zp_member"
                )
            )
            filename = record["source_file"] if village else body["source_file"]
            collection = "sarpanch" if village else "councils"
            locator = (
                str(record["source_row"])
                if village
                else (f"{body['body_key']}:ward:{record['ward']}")
            )
            source = f"data/collections/chunavdata_{collection}_2026/raw/{filename}"
            got = {
                "state": STATE,
                "year": "2026",
                "tier": office,
                "tier_local": {
                    "gp_head": "sarpanch",
                    "block_member": "panchayat_samiti_member",
                    "zp_member": "zila_parishad_member",
                }[office],
                "election_type": "General Election",
                "election_duration": "OCT-NOV 2026",
                "listing_scope": "partial",
                "district": record["district_raw"] if village else body["district"],
                "winner": record["winner_name"],
                "winner_basis": "published",
                "votes": integer(record["winner_votes"]),
                "runner_up": blank(record["runner_up_name"]),
                "runner_up_votes": integer(record["runner_up_votes"]),
                "unopposed": str(int(record["unopposed"])),
                "source_path": source,
                "source_record_id": f"{filename}:{locator}",
                "source_locator": f"{filename}:{locator}",
            }
            if record["reserved_raw"]:
                got.update(reservation(record["reserved_raw"]))
            else:
                got["gender_stated"] = "0"
            if village:
                got.update(
                    block=place(record["samiti_raw"]),
                    gram_panchayat=record["gp_raw"],
                    total_candidates_stated=integer(record["candidate_count"]),
                    electorate=integer(record["electors"]),
                    votes_polled=integer(record["votes_polled"]),
                    rejected_votes=integer(record["votes_rejected"]),
                    valid_votes=integer(record["votes_valid"]),
                    poll_percentage=str(record["poll_pct"]),
                    nota_votes=integer(record["nota_votes"]),
                    tendered_votes=integer(record["votes_tendered"]),
                    winner_pledge_url=record["pledge_path"],
                )
            else:
                got.update(
                    body=body["body_name"],
                    seat_no=integer(record["ward"]),
                    party=record["winner_party"],
                    margin=integer(record["margin"]),
                )
                if office == "block_member":
                    got["block"] = place(body["body_name"])
            groups[office].append(got)
    for office in ("gp_head", "block_member", "zp_member"):
        rows = groups[office]
        check_units(office, "2026", rows)
        yield {
            "dataset_id": f"rajasthan/{office}/2026",
            "state": STATE,
            "rows": rows,
            "provenance_level": "row",
            "unit_of_observation": "seat",
        }


def slices(root):
    yield from old_panel_slices(root)
    yield from block_member_slices(root)
    yield from zp_member_slices(root)
    candidates = read_table(root, CONTESTING_FILE, DECLARED[CONTESTING_FILE])
    winners = read_table(root, WINNER_FILE, DECLARED[WINNER_FILE])
    nominations = read_table(root, NOMINATION_FILE, DECLARED[NOMINATION_FILE])
    yield from head_slices(root, candidates, winners, nominations)
    wards = read_table(root, WARD_FILE, DECLARED[WARD_FILE])
    yield from ward_slices(wards)
    yield from result_slices_2026(root)


def links(root):
    """The sibling's sarpanch seat links, keyed by both seats' source ids."""
    root = pathlib.Path(root)
    winners = read_table(root, WINNER_FILE, DECLARED[WINNER_FILE])
    # a roster row's contest may be dated 2020, 2021 or 2022
    contests = roster_contests(root, winners)
    contest_year = {
        located: event_year(row)
        for row in general(winners)
        if (located := contest_locator(contests, row))
    }
    event_keys = contest_keys(root)
    for (first, second), relative in LINKS.items():
        for r in pq.read_table(root / relative).to_pylist():
            later = r[f"source_id_{second}"]
            yield {
                "from_dataset_id": f"rajasthan/gp_head/{first}",
                "from_locator": (
                    event_keys[
                        int(r["source_id_2020"].removeprefix("sarpanch_winners:"))
                    ]
                    if first == "2020"
                    else r[f"source_id_{first}"]
                ),
                "to_dataset_id": "rajasthan/gp_head/"
                + (contest_year.get(later, second) if second == "2020" else second),
                "to_locator": later,
                "link_pass": r["link_basis"],
                "name_score": r["name_score"],
                "source_path": relative,
            }


SUPPLEMENTAL_COLUMNS = [
    "dataset_id",
    "row_id",
    "state",
    "year",
    "election_type",
    "election_duration",
    "district",
    "block",
    "gp_no",
    "gram_panchayat",
    "nominations_filed",
    "nomination_candidates",
    "validly_nominated_candidates",
    "withdrawals",
    "nominated_unopposed",
    "contestants",
    "source_repo",
    "source_commit",
    "source_path",
    "provenance_level",
]


SUPPLEMENTAL_PARQUETS = {
    f"supplemental_rajasthan_{name}_2026.parquet": f"{RESULT_2026}{name}.parquet"
    for name in PARTY_REPORTS
}


def supplemental(root):
    rows = read_table(root, NOMINATION_FILE, DECLARED[NOMINATION_FILE])
    out = []
    by_year = collections.Counter()
    for raw in rows:
        year = event_year(raw)
        material = "|".join(event_key(raw, "gram_panchayat"))
        out.append(
            {
                "dataset_id": f"rajasthan/nomination_stats/{year}",
                "row_id": hashlib.sha1(material.encode("utf-8")).hexdigest()[:12],
                "state": STATE,
                "year": year,
                "election_type": blank(raw.get("election_type")),
                "election_duration": blank(raw.get("election_duration")),
                "district": blank(raw.get("district")),
                "block": place(raw.get("panchayat_samiti")),
                "gp_no": integer(raw.get("gp_no")),
                "gram_panchayat": blank(raw.get("gram_panchayat")),
                **nomination_fields(raw),
                "source_path": NOMINATION_FILE,
                "provenance_level": "dataset",
            }
        )
        by_year[year] += 1
    if dict(by_year) != NOMINATION_UNITS:
        raise SystemExit(
            f"{REPO}: nomination units are {dict(by_year)!r}, "
            f"{NOMINATION_UNITS!r} declared"
        )
    return {
        "name": "supplemental_rajasthan_nomination_stats.parquet",
        "columns": SUPPLEMENTAL_COLUMNS,
        "rows": out,
    }
