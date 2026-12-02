"""Generate the coverage table in README.md, and check that its links work.

The readme is the index of record for this whole family of repos, and it has
drifted twice already: Haryana sat blank after being built, `data/karnatka/` was
a typo nobody caught, and ten states had raw documents on disk while their rows
said nothing. A hand-maintained index will drift again, so it is generated.

Three sources feed it:

  * **parsed datasets** in `data/<state>/`, identified by their columns rather
    than their filenames, because a held third-party file can match any
    sensible filename glob without being one of ours;
  * **raw holdings** from `data/source_search/inventory.csv`, so a state with
documents but no
    parser reads "raw, unparsed" instead of looking empty;
  * **sibling repos**, for the states that were split out.

Every link is verified: relative paths must exist on disk and http(s) links must
answer 2xx (Harvard Dataverse answers its landing pages with 202). `--check`
exits non-zero on a dead link, so this can gate the index the same way the
validate scripts gate the data.
"""

import argparse
import collections
import csv
import gzip
import hashlib
import json
import re
import sys

import pyarrow.parquet as pq

from local_elections.common import sources
from local_elections.paths import ROOT, historical_path
from local_elections.states.assam import controls_2025 as assam_controls

DATA = ROOT / "data"
README = ROOT / "docs/coverage.md"

START, END = "<!-- coverage:start -->", "<!-- coverage:end -->"
SLICE_START, SLICE_END = "<!-- slices:start -->", "<!-- slices:end -->"

from local_elections.common import (  # noqa: E402 - after DATA, which it needs
    datasets,
    fetch,
    reference,
)
from local_elections.common.runlog import command  # noqa: E402

# States split into their own repositories.
# States parsed in a repository of their own, with the files that hold the
# parse. The files are named rather than globbed: summing every CSV in a repo
# counted Haryana's download manifest as 187 seats, and would have counted
# quota_raj's copy of Uttar Pradesh - which is byte-identical to
# local_elections_up - as a second Uttar Pradesh.
SIBLINGS = {
    "Haryana": {
        "repo": "local_elections_haryana",
        "years": "2000, 2005, 2010, 2016, 2022",
        "tiers": "gp_head, gp_ward",
        "remaining": (
            "2000 covers 5,932 of the commission's 6,035 GPs (113 of 114 "
            "blocks), transcribed from gazette scans; winner sex is "
            "name-inferred, as no record prints it; 2016 and 2022 cannot be "
            "compared after the 2020 change to the BC-A and women's quotas"
        ),
        "files": [
            "data/release/2000/gram_panchayat_head_seat_reservation.parquet",
            "data/release/2000/gram_panchayat_ward_member_seat_reservation.parquet",
            "data/release/2005/gram_panchayat_head_seat_reservation.parquet",
            "data/release/2005/gram_panchayat_ward_member_seat_reservation.parquet",
            "data/release/2010/gram_panchayat_head_seat_reservation.parquet",
            "data/release/2010/gram_panchayat_ward_member_seat_reservation.parquet",
            "data/release/2016/gram_panchayat_head_seat_reservation.parquet",
            "data/release/2016/gram_panchayat_ward_member_seat_reservation.parquet",
            "data/release/2022/gram_panchayat_head_seat_reservation.parquet",
            "data/release/2022/gram_panchayat_ward_member_seat_reservation.parquet",
        ],
    },
    "Bihar": {
        "repo": "local_elections_bihar",
        "years": "2001, 2006, 2011, 2016, 2021",
        "tiers": "gp_head, gp_ward, block_member, zp_member, kachahari_head, kachahari_member",  # noqa: E501
        "standardized": "the 2006 mukhiya series uses 8,013 official records",
        "remaining": (
            "30,764 seats of 2016 answer 'Record not Found' and print no "
            "reservation; 2021 winner education is transcribed for Arwal only"
        ),
        "files": [
            "data/release/2001/mukhiya_winners.parquet",
            "data/release/2006/seats.parquet",
            "data/release/2006/winner_profiles.parquet",
            "data/release/2011/mukhiya_reports/winner_records.parquet",
            "data/release/2016/seats.parquet",
            "data/release/2016/candidates.parquet",
            "data/release/2016/winners.parquet",
            "data/release/2021/seats.parquet",
            "data/release/2021/candidates.parquet",
            "data/release/2021/winners.parquet",
            "data/release/2021/term_feed_reservations.parquet",
        ],
    },
    "Kerala": {
        "repo": "local_elections_kerala",
        "years": "2010, 2015, 2020",
        "tiers": "gp_ward, block_member, zp_member, ulb_ward",
        "files": ["data/release/elected_members_2010_2020.parquet"],
    },
    "Uttar Pradesh": {
        "repo": "local_elections_up",
        "years": "2005, 2010, 2015, 2021",
        "tiers": "gp_head",
        "files": [
            "data/release/2005/gram_panchayat_head_winner_list.parquet",
            "data/release/2010/gram_panchayat_head_winner_list.parquet",
            "data/release/2015/gram_panchayat_head_winner_list.parquet",
            "data/release/2021/gram_panchayat_head_candidate_record.parquet",
        ],
    },
    "Uttarakhand": {
        "repo": "local_elections_uttarakhand",
        "years": "2008, 2014, 2019",
        "tiers": "gp_head, block_member, zp_member",
        "files": [
            "data/release/panchayat_candidates.parquet",
            "data/release/panchayat_candidates_haridwar.parquet",
        ],
    },
    # The standardized rural panels live with the state's election data;
    # caste_category and female_reserved are already separate columns.
    "Rajasthan": {
        "repo": "local_elections_rajasthan",
        "years": "2005, 2010, 2015, 2020, 2021, 2022, 2026",
        "tiers": "gp_head, gp_ward, block_member, zp_member",
        "files": [
            "data/release/2005/panchayat_samiti_results.parquet",
            "data/release/2010/panchayat_samiti_results.parquet",
            "data/release/2005/zila_parishad_results.parquet",
            "data/release/2010/zila_parishad_results.parquet",
            "data/release/2005/sarpanch_results.parquet",
            "data/release/2010/sarpanch_results.parquet",
            "data/release/2015/sarpanch_results.parquet",
            "data/release/2020/sarpanch_reservations.parquet",
            "data/release/sarpanch_candidates.parquet",
            "data/release/sarpanch_winners.parquet",
            "data/release/ward_member_winners.parquet",
            "data/release/nomination_stats.parquet",
            "data/release/2026/sarpanch_winners.parquet",
            "data/release/2026/council_ward_results.parquet",
        ],
        "standardized": "185,494 rural seat events, 68,202 candidates, and "
        "13,473 GP-event nomination summaries are standardized. "
        "The 2026 results are provisional",
        "remaining": "the 2015 Panchayat Samiti book and the 2015 and 2020 "
        "Zila Parishad books remain unparsed; municipal material is held "
        "outside the rural master",
    },
    "Jharkhand": {
        "repo": "local_elections_jharkhand",
        "years": "2015, 2022",
        "tiers": "gp_head, gp_ward, block_member, zp_member",
        "files": [
            "data/release/2015/mukhiya_results.parquet",
            "data/release/2022/mukhiya_results.parquet",
            "data/release/2015/ward_member_results.parquet",
            "data/release/2015/panchayat_samiti_results.parquet",
            "data/release/2015/zila_parishad_results.parquet",
            "data/release/linkage/gp_2015_2022.parquet",
        ],
        "remaining": "2015 ward and zila parishad seats from 11 of 24 districts; "
        "2022 mukhiya seats only; winner sex is name-inferred",
    },
    "Tamil Nadu": {
        "repo": "local_elections_tamil_nadu",
        "years": "2011, 2019, 2021",
        "tiers": "gp_head, gp_ward, block_member, zp_member",
        "files": [
            "data/release/2011/vp_president_results.parquet",
            "data/release/2019/vp_president_results.parquet",
            "data/release/2021/vp_president_results.parquet",
            "data/release/2011/ward_results.parquet",
            "data/release/2019/ward_results.parquet",
            "data/release/2021/ward_results.parquet",
            "data/release/linkage/vp_2011_2019.parquet",
            "data/release/linkage/vp_2011_2021.parquet",
        ],
        "remaining": "the heads of the union and district panchayats are "
        "not collected; 2011 village ward sheets print winners only; the 2011 "
        "president reservation roster and the 2001 amendments are separate "
        "exports there, not pooled",
    },
    "Odisha": {
        "repo": "local_elections_odisha",
        "years": "2017, 2022",
        "tiers": "gp_head",
        "files": [
            "data/release/2017/sarpanch_winners.parquet",
            "data/release/2022/sarpanch_winners.parquet",
        ],
        "remaining": "winners only, with no reservation per GP; no adapter, so "
        "nothing is pooled",
    },
    "Telangana": {
        "repo": "local_elections_telangana",
        "years": "2019, 2025",
        "tiers": "gp_head, gp_ward",
        "files": [
            "data/release/2019/sarpanch_results.parquet",
            "data/release/2019/ward_results.parquet",
            "data/release/2025/sarpanch_results.parquet",
            "data/release/2025/ward_results.parquet",
            "data/release/linkage/gp_2019_2025.parquet",
        ],
        "standardized": "24,753 sarpanch seats (2019 and 2025), 49,823 2019 "
        "and 62,990 2025 ward seats, and 11,464 seat links are standardized",
        "remaining": "the commission publishes about 56% of 2025 wards and no "
        "2025 women's ward reservation; 2020-21 municipal results are held "
        "in the sibling but not parsed",
    },
}

# Held here, in someone else's column layout, and nobody has parsed it. This is
# a different thing from SIBLINGS and must not share a label with it: these are
# open work, not coverage already achieved.
LEGACY = {
    "West Bengal": (
        "2018 delimitation-and-reservation gazettes, 20 districts",
        "west_bengal",
    ),
    "Karnataka": ("gram panchayat head, 1993/2000/2002/2005/2007", "karnataka"),
}

# Urban local bodies only. Not a gap in rural coverage and not open work here -
# the Trivedi Centre holds urban material, and the master is being landed for
# panchayati raj first. Kept visible so "nothing for Maharashtra" is not read as
# "nothing acquired".
URBAN_ONLY = {
    "NCT of Delhi": ("2007, 2012, 2017", "delhi"),
}

# Directory name in data/ -> printed state name.
DIRECTORY_NAMES = {
    "andhra_pradesh": "Andhra Pradesh",
    "jammu_and_kashmir": "Jammu & Kashmir",
    "west_bengal": "West Bengal",
    "uttar_pradesh": "Uttar Pradesh",
    "madhya_pradesh": "Madhya Pradesh",
    "tamil_nadu": "Tamil Nadu",
    "delhi": "NCT of Delhi",
    "himachal_pradesh": "Himachal Pradesh",
}

# States with no panchayati raj reservation to collect. Recording why is
# information, not an admission of a gap.
NO_PRI = {
    "Meghalaya": "Sixth Schedule - autonomous district councils, no PRI",
    "Mizoram": "Sixth Schedule - village councils, no PRI",
    "Nagaland": "Article 371A - village councils, no PRI",
}

# A held PDF that is not cited by a parsed row is not automatically missing
# data. It may be an unparsed source series, a draft superseded by a final
# order, an urban document, or a second statement of a seat already parsed.
# Inventory can count those files but cannot decide which case applies, so the
# evidence-backed classification lives here and is printed beside the count.
REMAINING_WORK = {
    "Maharashtra": (
        "Mumbai only: the 1997, 2002 and 2007 BMC councils lack a seat-reservation "
        "roster (2007 has the women's flag as a supplemental file); the ~28,000 "
        "rural gram panchayats are absent entirely"
    ),
    "Andhra Pradesh": (
        "all 13 GP district gazettes are held; 8 are parsed and 5 remain "
        "unparsed; 32 held PDFs cover MPTC, ZPTC, MPP, and MPL tiers and "
        "remain unparsed"
    ),
    "Assam": (
        f"{assam_controls.UNPARSED_DISTRICT_NOTIFICATIONS} held 2025 district "
        "PRI scans remain unparsed"
    ),
    "Chandigarh": (
        "5 held municipal and election-report PDFs need a rural-scope review"
    ),
    "Goa": (
        "the 2017 and 2022 rosters are incomplete; 10 held cycle files are "
        "not linked to parsed rows"
    ),
    "Himachal Pradesh": "1 held scan needs a seat-level scope review and OCR",
    "Jammu & Kashmir": (
        "2016 is parsed from all 25 held PDFs; 13 files from 2010 and 2018 "
        "produce no rows"
    ),
    "Karnataka": (
        "244 of 248 unlinked PDFs were reviewed as duplicate reservation "
        "statements or aggregate forms, not missing seats; 4 produce no rows"
    ),
    "Madhya Pradesh": "2 held scans need a seat-level scope review and OCR",
    "Puducherry": (
        "the 2021 panchayat notification is a 60-page scan that needs OCR; "
        "the other held notification is municipal"
    ),
    "West Bengal": (
        "Separate 1998–2023 GP office, ward and results data have source-linked "
        "parsers and review queues ([GP data](data/west_bengal/release/README.md)); "
        "the final 2018 ZP gazettes "
        "are parsed, while their 19 drafts are not additional final seats"
    ),
}

ALL_STATES = [
    "Andaman & Nicobar Islands",
    "Andhra Pradesh",
    "Arunachal Pradesh",
    "Assam",
    "Bihar",
    "Chandigarh",
    "Chhattisgarh",
    "Dadra & Nagar Haveli and Daman & Diu",
    "Goa",
    "Gujarat",
    "Haryana",
    "Himachal Pradesh",
    "Jammu & Kashmir",
    "Jharkhand",
    "Karnataka",
    "Kerala",
    "Ladakh",
    "Lakshadweep",
    "Madhya Pradesh",
    "Maharashtra",
    "Manipur",
    "Meghalaya",
    "Mizoram",
    "Nagaland",
    "NCT of Delhi",
    "Odisha",
    "Puducherry",
    "Punjab",
    "Rajasthan",
    "Sikkim",
    "Tamil Nadu",
    "Telangana",
    "Tripura",
    "Uttar Pradesh",
    "Uttarakhand",
    "West Bengal",
]


def pretty(directory):
    return DIRECTORY_NAMES.get(directory, directory.replace("_", " ").title())


def unmapped_directories():
    """Directories under data/ whose name does not resolve to a state.

    A directory that fails to map is not an error anywhere - it simply never
    matches, and the state is reported as "not held" while its documents sit on
    disk. That is what happened to Himachal: pretty("himachal") is "Himachal",
    the state is listed as "Himachal Pradesh", and una_2020.pdf was reported as
    nothing acquired. Checked rather than assumed, because the failure is
    silent by construction.
    """
    names = {p.name for p in DATA.iterdir() if p.is_dir()}
    names |= set(raw_holdings())
    # derived output is not a state, and datasets.py is the one place that says so
    names -= datasets.DERIVED
    return sorted(n for n in names if pretty(n) not in ALL_STATES)


def parsed_datasets():
    """Every CSV in data/ that carries our schema, keyed by state name."""
    found = collections.defaultdict(
        lambda: {"years": set(), "tiers": set(), "rows": 0, "dir": None}
    )
    for path, rows in datasets.parsed():
        state = rows[0]["state"] or pretty(path.parent.parent.name)
        entry = found[state]
        entry["dir"] = path.parent.parent.name
        entry["rows"] += len(rows)
        entry["years"] |= {r["year"] for r in rows if r["year"]}
        entry["tiers"] |= {r["tier"] for r in rows if r["tier"]}
    return found


def raw_holdings():
    """States with source documents but no parsed output yet."""
    path = DATA / "source_search/inventory.csv"
    if not path.exists():
        return {}
    holdings = collections.defaultdict(lambda: collections.Counter())
    with path.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            holdings[row["state"]][row["format"]] += 1
    return holdings


def unlinked_source_pdfs():
    """Held PDFs not linked from any parsed row, keyed by state directory."""
    inventory = DATA / "source_search/inventory.csv"
    if not inventory.exists():
        return {}
    cited = collections.defaultdict(set)
    for path, rows in datasets.parsed():
        cited[path.parent.parent.name] |= {
            row.get("source_path", "") for row in rows if row.get("source_path")
        }
    held = collections.defaultdict(set)
    with inventory.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row.get("kind") == "pdf":
                held[row["state"]].add(historical_path(f"data/{row['path']}", ROOT))
    return {
        directory: paths - cited.get(directory, set())
        for directory, paths in held.items()
        if paths - cited.get(directory, set())
    }


def sibling_rows(spec):
    """Count the rows in a sibling's named parse files.

    Only the declared files, never a glob: summing every CSV in a repository
    counted Haryana's 187-row download manifest as seats, and would have counted
    quota_raj's byte-identical copy of Uttar Pradesh as a second Uttar Pradesh.

    CSV files are counted as records rather than lines, and Parquet files are
    counted from their footer metadata without loading their columns.
    """
    directory = ROOT.parent / spec["repo"]
    pins_path = ROOT / "data/sources.json"
    pins = json.loads(pins_path.read_text()) if pins_path.exists() else {}
    pin = pins.get(spec["repo"])
    if pin:
        # fills the pinned cache first; reading it unfilled reported every
        # file of a fresh pin as missing
        directory = sources.resolve(spec["repo"])[0]
    if not directory.exists():
        return "-"
    total, missing = 0, 0
    for relative in spec["files"]:
        path = directory / relative
        if not path.exists():
            missing += 1
            continue
        if pin and relative in pin["files"]:
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            if digest != pin["files"][relative]:
                raise ValueError(f"Pinned coverage input checksum mismatch: {path}")
        if path.suffix == ".parquet":
            total += pq.read_metadata(path).num_rows
        elif path.suffix == ".csv" or path.name.endswith(".csv.gz"):
            # Records, not lines. Bihar's addresses contain embedded newlines,
            # so counting lines reported 692,314 where the six files hold
            # 645,605 records, a 7% overstatement printed as a fact.
            csv.field_size_limit(10**7)
            opener = gzip.open if path.name.endswith(".gz") else open
            with opener(
                path,
                "rt",
                encoding="utf-8",
                errors="replace",
                newline="",
            ) as fh:
                total += max(sum(1 for _ in csv.reader(fh)) - 1, 0)
        else:
            raise RuntimeError(f"unsupported sibling data file: {path}")
    note = f"{missing} missing file{'s' if missing != 1 else ''}" if missing else ""
    if not total:
        return note or "0"
    return f"{total:,}" + (f" + {note}" if note else "")


def build_rows():
    parsed = parsed_datasets()
    raw = raw_holdings()
    unlinked = unlinked_source_pdfs()
    by_directory = {v["dir"]: k for k, v in parsed.items() if v["dir"]}

    table = []
    for state in ALL_STATES:
        if state in parsed:
            entry = parsed[state]
            extra = len(unlinked.get(entry["dir"], ()))
            remaining = REMAINING_WORK.get(state, "—")
            if extra and state not in REMAINING_WORK:
                remaining = (
                    f"{extra} held PDFs are not linked to parsed rows; "
                    "see the state readme"
                )
            table.append(
                (
                    state,
                    ", ".join(sorted(entry["tiers"])),
                    ", ".join(sorted(entry["years"])),
                    f"{entry['rows']:,}",
                    "parsed",
                    remaining,
                    f"[data/{entry['dir']}/](data/{entry['dir']}/)",
                )
            )
            continue
        if state in SIBLINGS:
            spec = SIBLINGS[state]
            url = f"https://github.com/in-rolls/{spec['repo']}"
            table.append(
                (
                    state,
                    spec["tiers"],
                    spec["years"],
                    sibling_rows(spec),
                    "parsed",
                    "; ".join(
                        part
                        for part in (
                            spec.get("standardized", ""),
                            spec.get("remaining", "see sibling repository"),
                        )
                        if part
                    ),
                    f"[{spec['repo']}]({url})",
                )
            )
            continue
        if state in LEGACY:
            years, directory = LEGACY[state]
            table.append(
                (
                    state,
                    "-",
                    years,
                    "-",
                    "tables, other layout",
                    "parse the held tables into the common schema",
                    f"[data/{directory}/](data/{directory}/)",
                )
            )
            continue
        if state in URBAN_ONLY:
            years, directory = URBAN_ONLY[state]
            table.append(
                (
                    state,
                    "`ulb_ward`",
                    years,
                    "-",
                    "urban only",
                    "rural data are not held here",
                    f"[data/{directory}/](data/{directory}/)",
                )
            )
            continue
        if state in NO_PRI:
            table.append(
                (state, "-", "-", "-", "not applicable", "none", NO_PRI[state])
            )
            continue

        directory = next(
            (d for d in raw if pretty(d) == state and d not in by_directory), None
        )
        if directory:
            counts = raw[directory]
            text = ", ".join(
                f"{n} {k}"
                for k, n in counts.most_common()
                if k in ("digital-text", "scan", "encoded-text", "mixed", "tabular")
            )
            table.append(
                (
                    state,
                    "-",
                    "-",
                    "-",
                    "no parsed rows",
                    REMAINING_WORK.get(
                        state, "review the held documents and parse any seat rosters"
                    ),
                    f"[data/{directory}/](data/{directory}/) - {text}",
                )
            )
        else:
            table.append(
                (
                    state,
                    "-",
                    "-",
                    "-",
                    "not held",
                    "acquire and assess a seat-level rural source",
                    "-",
                )
            )
    return table


def slices():
    """One entry per state x year x tier - the grain the data actually has.

    The state-level table collapses years into a cell, which reads as though
    Goa's three cycles are comparable. They are not: 2012 is complete and names
    the winner, while 2017 and 2022 are partial nomination lists. Splitting by
    slice puts the caveat next to the number.
    """
    grouped = collections.defaultdict(list)
    directory_of = {}
    for path, rows in datasets.parsed():
        for row in rows:
            key = (row.get("state", ""), row.get("year", ""), row.get("tier", ""))
            grouped[key].append(row)
            directory_of[key] = path.parent.parent.name

    out = []
    for (state, year, tier), rows in sorted(grouped.items()):
        total = len(rows)
        women = sum(1 for r in rows if str(r.get("woman_reserved")) == "1")
        districts = {
            r.get("district") for r in rows if (r.get("district") or "").strip()
        }
        out.append(
            {
                "state": state,
                "year": year,
                "tier": tier,
                "rows": total,
                "women": 100.0 * women / max(total, 1),
                "districts": len(districts),
                "coverage": _coverage(state, year, tier, rows),
                "notes": "; ".join(_notes(state, year, tier, rows, len(districts))),
                "dir": directory_of[(state, year, tier)],
            }
        )
    return out


def _coverage(state, year, tier, rows):
    """Rows against a published total, comparing like with like."""
    spec = reference.published(state, year, tier)
    total = spec.get("total")
    if not total:
        return "—"
    counted = rows
    if spec.get("basis") == "elected":
        # an "elected" figure excludes seats nobody holds
        counted = [r for r in rows if str(r.get("vacant", "")) != "1"]

    # Compare like with like. Goa's 186 counts *panchayats*, and the rows are
    # wards - dividing one by the other reported 797% coverage, which is the
    # same unit error that once made Haryana 2016 look like a 102% over-count.
    unit = spec.get("unit", "seats")
    if unit == "panchayats":
        n = len({(r.get("block"), r.get("gram_panchayat")) for r in counted})
    else:
        n = len(counted)
    return f"{100.0 * n / total:.0f}% of {total:,} {unit}"


def _notes(state, year, tier, rows, districts):
    """Caveats derived from the rows, so they cannot go stale."""
    notes = []
    if not any((r.get("winner") or "").strip() for r in rows):
        notes.append("no winner published")
    if rows and rows[0].get("listing_scope") == "reserved_only":
        notes.append(
            "**reserved seats only** — shares are a property of the "
            "document, not of the state"
        )
    if rows and rows[0].get("script") == "krutidev":
        notes.append("place names not transliterated")

    expected = reference.districts_expected(state, year)
    if expected and districts and districts < expected:
        notes.append(f"partial: {districts} of {expected} districts")

    flags = [r.get("ward_list_complete") for r in rows]
    known = [f for f in flags if f in ("0", "1")]
    if known and len(known) > 0.1 * len(rows):
        share = 100.0 * sum(1 for f in known if f == "1") / len(known)
        notes.append(f"ward list complete for {share:.0f}% of rows with a stated count")
    # the full reasoning, and what would close each gap, lives in docs/worklist.md
    return notes


def render_slices(entries):
    head = (
        "| State | Year | Tier | Rows | Women | Districts | vs published | "
        "Notes | Where |\n|---|---|---|---|---|---|---|---|---|\n"
    )
    body = ""
    for e in entries:
        body += (
            f"| {e['state']} | {e['year']} | `{e['tier']}` | "
            f"{e['rows']:,} | {e['women']:.0f}% | {e['districts']} | "
            f"{e['coverage']} | {e['notes'] or '—'} | "
            f"[data/{e['dir']}/](data/{e['dir']}/) |\n"
        )
    return head + body


def render(table):
    head = (
        "| State | Tier | Years | Rows | Coverage | Remaining work | Where |\n"
        "|---|---|---|---|---|---|---|\n"
    )
    body = "".join("| " + " | ".join(cells) + " |\n" for cells in table)
    return head + body


def links_in(text):
    return re.findall(r"\[[^\]]*\]\(([^)]+)\)", text)


def check_links(text, base=None, remote=True):
    """Relative paths must exist; http(s) links must answer 200.

    `base` is the directory the links are written relative to - the state
    readmes live a level down, so their `../../docs/sources.md` resolves against
    data/<state>/ and not against the repository root.

    A request that could not be answered is **not** reported as a dead link.
    It used to be: any exception became one, so a rate limit or a timeout read
    as "the state took its gazette down". Those come back as `unanswered` and
    are the caller's to weigh, because a link this run could not check is not
    the same as a link that is gone.
    """
    base = base or ROOT
    dead, unanswered = [], []
    for target in sorted(set(links_in(text))):
        if target.startswith(("http://", "https://")):
            if not remote:
                continue
            try:
                response = fetch.probe(target, timeout=30)
            except fetch.Unanswered as exc:
                unanswered.append((target, str(exc)))
                continue
            if not 200 <= response.status_code < 300:
                dead.append((target, response.status_code))
        else:
            local = target.split("#", 1)[0]
            if local and not (base / local).resolve().exists():
                dead.append((target, "missing on disk"))
    return dead, unanswered


@command("document", artifact="coverage")
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--check",
        action="store_true",
        help="check generated content and local links without writing files",
    )
    ap.add_argument(
        "--dry-run",
        action="store_true",
        help="print the table without writing docs/coverage.md",
    )
    ap.add_argument(
        "--check-remote", action="store_true", help="also probe external links"
    )
    args = ap.parse_args()

    unmapped = unmapped_directories()
    if unmapped:
        print(f"  directories that map to no state: {unmapped}")

    table = build_rows()
    rendered = render(table).replace("](data/", "](../data/")
    entries = slices()
    rendered_slices = render_slices(entries).replace("](data/", "](../data/")

    if args.dry_run:
        print(rendered_slices)
        print(rendered)
    else:
        text = README.read_text(encoding="utf-8")
        for start, end, block_body in (
            (SLICE_START, SLICE_END, rendered_slices),
            (START, END, rendered),
        ):
            block = f"{start}\n\n{block_body}\n{end}"
            if start in text and end in text:
                text = re.sub(
                    re.escape(start) + r".*?" + re.escape(end), block, text, flags=re.S
                )
            else:
                text = text.rstrip() + "\n\n" + block + "\n"
        text = text.rstrip() + "\n"
        if args.check:
            if text != README.read_text(encoding="utf-8"):
                print("Coverage is stale; run make coverage")
                return 1
        else:
            README.write_text(text, encoding="utf-8")
            print(f"wrote {README} ({len(entries)} slices, {len(table)} states)")

    status = collections.Counter(row[4] for row in table)
    print("  " + "  ".join(f"{k}={v}" for k, v in status.most_common()))

    if args.check:
        dead, unanswered = check_links(
            README.read_text(encoding="utf-8"), README.parent, remote=args.check_remote
        )
        documents = [ROOT / "README.md", *(ROOT / "docs").glob("*.md")]
        documents += [
            path
            for path in DATA.rglob("*.md")
            if "raw" not in path.parts and "integration" not in path.parts
        ]
        for path in sorted(set(documents) - {README}):
            more_dead, more_unanswered = check_links(
                path.read_text(encoding="utf-8"), path.parent, remote=args.check_remote
            )
            label = path.relative_to(ROOT)
            dead += [(f"{label}: {t}", why) for t, why in more_dead]
            unanswered += [(f"{label}: {t}", why) for t, why in more_unanswered]
        if unanswered:
            # not a failure: a link we could not check is not a link that is
            # gone, and calling it one would put a state's gazette on the
            # dead list because we were asking too fast
            print(f"\n{len(unanswered)} link(s) could not be checked:")
            for target, why in unanswered:
                print(f"   {target}  -> {why}")
        if dead:
            print(f"\n{len(dead)} dead link(s):")
            for target, why in dead:
                print(f"   {target}  -> {why}")
            return 1
        unchecked = f" ({len(unanswered)} unchecked)" if unanswered else ""
        print(f"  all links resolve{unchecked}")
        if unmapped:
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
