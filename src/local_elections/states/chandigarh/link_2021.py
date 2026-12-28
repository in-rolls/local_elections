"""Attach both gazettes' descriptions to the manually reviewed Chandigarh links."""

import csv
import re
import subprocess

from local_elections.common.runlog import command
from local_elections.paths import ROOT

BASE = ROOT / "data/chandigarh"


def descriptions(path, first, last, pattern, stop):
    text = subprocess.check_output(
        ["pdftotext", "-layout", "-f", str(first), "-l", str(last), str(path), "-"],
        text=True,
    )
    result = {}
    for page, body in enumerate(text.split("\f"), first):
        body = re.split(stop, body)[0]
        lines = [
            line for line in body.splitlines() if not re.fullmatch(r"\s*\d+\s*", line)
        ]
        body = "\n".join(lines)
        headings = list(re.finditer(pattern, body, re.M))
        for i, match in enumerate(headings):
            number = int(match[1])
            end = headings[i + 1].start() if i + 1 < len(headings) else len(body)
            if number in result:
                raise ValueError(f"Duplicate ward {number}")
            result[number] = (page, " ".join(body[match.end() : end].split()))
    return result


@command("link", artifact="chandigarh_2021")
def main():
    old = descriptions(
        BASE / "raw/election-report-2011.pdf",
        16,
        18,
        r"^\s*(\d+)\.\s+",
        "KRISHNA MOHAN",
    )
    new = descriptions(
        BASE / "raw/urban_expansion/election_report_2021.pdf",
        20,
        21,
        r"^\s*Ward[- ]?(\d+)\s+",
        r"\n\s*\*\s+This area",
    )
    assert set(old) == set(range(1, 27))
    assert set(new) == set(range(1, 36))
    with (BASE / "manual/ward_links_2016_2021.csv").open() as source:
        reviews = list(csv.DictReader(source))
    assert sorted(int(r["ward"]) for r in reviews) == list(range(1, 36))
    rows = []
    for r in reviews:
        ward = int(r["ward"])
        for token in r["prior_wards"].split("|"):
            page, extent = old[int(token)] if token else ("", "")
            rows.append(
                {
                    "ward_2021": ward,
                    "ward_2016": token,
                    "relation": r["relation"],
                    "basis": r["basis"],
                    "new_pdf_page": new[ward][0],
                    "new_extent": new[ward][1],
                    "old_pdf_page": page,
                    "old_extent": extent,
                }
            )
    with (BASE / "release/ward_links_2016_2021.csv").open("w") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
