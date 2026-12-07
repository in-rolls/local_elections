"""Reconcile the 2021 gazette with contemporary reporting on women elected."""

import csv
import gzip
import hashlib
import json
import re
from html.parser import HTMLParser

from local_elections.paths import ROOT

BASE = ROOT / "data/chandigarh"
RAW = BASE / "raw/urban_expansion"
HT = RAW / "hindustan_times_winners_2021.html.gz"
TOI = RAW / "times_of_india_winners_2021.html.gz"


class ArticleText(HTMLParser):
    """Collect visible text nodes from the stored newspaper HTML."""

    def __init__(self):
        super().__init__()
        self.hidden = False
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.hidden = True

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.hidden = False

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def article(path):
    data = path.read_bytes()
    receipt = json.loads(path.with_suffix(".gz.receipt.json").read_text())
    if hashlib.sha256(data).hexdigest() != receipt["sha256"]:
        raise ValueError(f"Article checksum changed: {path}")
    parser = ArticleText()
    parser.feed(gzip.decompress(data).decode("utf-8"))
    return " ".join(" ".join(parser.parts).split())


def write(winners, output):
    roster = article(HT)
    corroboration = article(TOI)
    if (
        "Thirteen women have won the election." not in roster
        or "Thirteen women have won in the recent held municipal corporation"
        " (MC) election, against the 12 reserved seats."
        not in corroboration
        or "Gurbax Rawat" not in corroboration
    ):
        raise ValueError("Reported winner totals or corroborating text changed")

    groups = (
        ("AAP", r"AAP has filed seven women candidates-- (.*?) for the MC polls", 7),
        ("BJP", r"The BJP has filed two women candidates, (.*?), while", 2),
        ("INC", r"the Congress has filed four women candidates, (.*?)\.", 4),
    )
    reported = {}
    for party, pattern, count in groups:
        match = re.search(pattern, roster)
        if match is None:
            raise ValueError(f"Missing {party} roster")
        names = re.split(r", | and ", match[1])
        if len(set(names)) != count:
            raise ValueError(f"Unexpected {party} roster length")
        reported.update({(party, name): name for name in names})
    # Ward 28, Congress: the gazette prints Nirmla; the newspaper prints Nirmala.
    reported[("INC", "Nirmla Devi")] = reported.pop(("INC", "Nirmala Devi"))

    wards = [r for r in winners if r["election_year"] == 2021]
    if sorted(r["ward_no"] for r in wards) != list(range(1, 36)):
        raise ValueError("Incomplete or duplicated 2021 ward returns")
    rows = []
    for row in sorted(wards, key=lambda r: r["ward_no"]):
        key = (row["party"], row["winner_name"])
        press_name = reported.pop(key, "")
        rows.append(
            {
                "ward_no": row["ward_no"],
                "winner_name": row["winner_name"],
                "party": row["party"],
                "woman_reserved": int(row["woman_reserved"]),
                "winner_woman": int(bool(press_name)),
                "reported_name": press_name,
                "basis": "named_in_roster" if press_name else "exhaustive_total",
                "gazette": row["source_path"],
                "gazette_page": row["source_page"],
                "roster_source": str(HT.relative_to(ROOT)),
                "total_source": str(TOI.relative_to(ROOT)),
            }
        )
    if reported or sum(r["winner_woman"] for r in rows) != 13:
        raise ValueError("The newspaper roster does not match 13 distinct winners")
    reserved = [r for r in rows if r["woman_reserved"]]
    if len(reserved) != 12 or any(not r["winner_woman"] for r in reserved):
        raise ValueError("Reserved-seat returns conflict with the roster")
    with (output / "winner_outcomes_2021.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    from local_elections.states.chandigarh.parse import winners_2021

    write(winners_2021(), BASE / "release")
