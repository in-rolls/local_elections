# Local elections in India

Which local-government seats in India were reserved for women, Scheduled Castes,
Scheduled Tribes and Backward Classes, and who won them. Each row is one seat in
one election: for example, ward 3 of Dhelawas village council in Alwar,
Rajasthan, in 2020, which was reserved for a Scheduled Tribe candidate and won by
Yogendra Meena.

| state | year | tier | district | gram_panchayat | ward_no | reserved_caste | reserved_woman | winner | votes |
|---|---|---|---|---|---|---|---|---|---|
| Goa | 2012 | gp_ward | North Goa | MAYEM-VAIGINIM | IV | NONE | 1 | Neha Mahendra Thanekar | 142 |
| Kerala | 2020 | gp_ward | Idukki | Vazhathope | 10 | NONE | 1 | NIMMY JAYAN | |
| Rajasthan | 2020 | gp_ward | ALWAR | DHELAWAS | 3 | ST | 0 | YOGENDRA MEENA | 102 |
| Uttar Pradesh | 2015 | gp_head | चित्रकूट | उडकीमाफी | | BC | 1 | कुसमादेवी | 219 |
| Uttarakhand | 2014 | zp_member | चमोली | | | SC | 1 | भागीरथी कुंजवाल | 23580 |

## Get the data

Download `pooled_data_v0.9.0.tar.gz` (178 MB) from the
[releases page](https://github.com/in-rolls/local_elections/releases/latest), or:

```bash
curl -LO https://github.com/in-rolls/local_elections/releases/download/v0.9.0/pooled_data_v0.9.0.tar.gz
mkdir local_elections_data
tar -xzf pooled_data_v0.9.0.tar.gz -C local_elections_data
```

The tables are in `data/master/`:

| Table | One row is | Files |
|---|---|---|
| Seats | one seat in one election | `master_<state>.parquet`, same columns in every state |
| Candidates | one person who stood | `candidates_<state>.parquet`, for Bihar, Rajasthan, Tamil Nadu, Uttar Pradesh and Uttarakhand |
| Extra fields | one further value a state's source gives for a seat | `master_extras.parquet`, as `row_id`, `column`, `value` |
| Supplements | varies | `supplemental_*.parquet`: the same seat linked across elections, and Rajasthan nomination and party counts |

Candidates and extra fields join to seats on `row_id`. Seat links join on
`from_row_id` and `to_row_id`. The Rajasthan tables stand alone.

```python
from pathlib import Path

import pandas as pd

master = Path("local_elections_data/data/master")
files = [f for f in master.glob("master_*.parquet") if f.stem != "master_extras"]
seats = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)

up = seats[(seats["state"] == "Uttar Pradesh") & (seats["year"] == 2021)]
print(up["reserved_woman"].mean())

candidates = pd.read_parquet(master / "candidates_uttar_pradesh.parquet")
up = up.assign(candidates=up["row_id"].map(candidates["row_id"].value_counts()))
print(up.groupby("reserved_woman")["candidates"].mean())
```

## What is covered

<!-- coverage:start -->

2,061,558 rows, one per seat per election, in 16 states, and 2,548,718 candidate rows.

| State | Election years | Offices (`tier`) | Rows |
|---|---|---|---:|
| Andhra Pradesh | 2020 | `gp_head`, `gp_ward` | 80,021 |
| Assam | 2025 | `block_head`, `block_member`, `block_vice_head`, `gp_head`, `gp_vice_head`, `gp_ward`, `zp_member` | 1,678 |
| Bihar | 2001, 2006, 2011, 2016, 2021 | `block_member`, `gp_head`, `gp_ward`, `kachahari_head`, `kachahari_member`, `zp_member` | 696,913 |
| Goa | 2012, 2017, 2022 | `gp_ward` | 2,948 |
| Gujarat | 2020 | `block_member`, `zp_member` | 1,178 |
| Haryana | 2000, 2005, 2010, 2016, 2022 | `gp_head`, `gp_ward` | 325,109 |
| Jammu & Kashmir | 2010, 2016, 2018 | `gp_head`, `gp_ward` | 28,498 |
| Jharkhand | 2015, 2022 | `block_member`, `gp_head`, `gp_ward`, `zp_member` | 33,850 |
| Karnataka | 1993, 2000, 2002, 2005, 2007, 2016 | `block_member`, `gp_head`, `zp_member` | 30,914 |
| Kerala | 2010, 2015, 2020 | `block_member`, `gp_ward`, `zp_member` | 55,725 |
| Rajasthan | 2005, 2010, 2015, 2020, 2021, 2022, 2026 | `block_member`, `gp_head`, `gp_ward`, `zp_member` | 185,494 |
| Tamil Nadu | 2011, 2019, 2021 | `block_member`, `gp_head`, `gp_ward`, `zp_member` | 238,723 |
| Telangana | 2019, 2025 | `gp_head`, `gp_ward` | 137,566 |
| Uttar Pradesh | 2005, 2010, 2015, 2021 | `gp_head` | 212,524 |
| Uttarakhand | 2008, 2010, 2014, 2015, 2019 | `block_member`, `gp_head`, `zp_member` | 29,592 |
| West Bengal | 2018 | `zp_member` | 825 |

<!-- coverage:end -->

`gp` is the gram panchayat (village council), `block` the middle tier and `zp` the
zila parishad (district council). `kachahari` is Bihar's village court.

## Before you use it

- **Winners:** Andhra Pradesh, Assam, Gujarat, Jammu & Kashmir, West Bengal,
  Goa 2017 and 2022, and Karnataka before 2016 give reservation only.
- **Missing reservation:** a blank `reserved_woman` or `reserved_caste` means the
  source doesn't say. Most blanks are in Telangana 2025 and Bihar 2001 and 2006.
  For 1,333 Andhra Pradesh seats, `reserved_woman` is 0 only by default; they
  carry `gender_not_stated` in `quality_flags`.
- **Shares:** drop rows where `listing_scope` is `reserved_only` before computing
  the share of seats reserved. Those sources list no unreserved seats.
- **Offices:** compare across states with `tier`, not `tier_local`. A *sarpanch*
  heads the village council in Rajasthan and the village court in Bihar.

## Documentation

- [Column definitions](schemas/master.json) for seats, and for
  [candidates](schemas/candidates.json) and [seat links](schemas/seat_links.json).
- [Guide to the pooled tables](data/master/readme.md): quality flags, how far each
  row can be traced to its source, and row counts by file.
- [Coverage by state, year and office](docs/coverage.md) and the
  [known gaps](docs/worklist.md).
- [Sources](docs/sources.md) and the [changelog](CHANGELOG.md).
- [Dataset site](https://in-rolls.github.io/local_elections/): downloads, coverage
  and the citation.

The [catalog of state tables](docs/year_first_catalog.csv) lists each state's own
tables, which keep the state's original columns. They live in
[separate repositories](docs/state_repositories.md).

City elections are kept apart from the pooled tables:
[Delhi](https://github.com/in-rolls/local_elections_delhi),
[Bengaluru and Chandigarh](data/search_log/urban_expansion/reports/urban_election_evidence.md),
[Mumbai](data/maharashtra/),
the [TCPD–CASI municipal data](data/reference/tcpd/README.md) and
[Tanushree Goyal's Delhi replication data](data/reference/goyal_9xpv4i/README.md).

## Rebuild or contribute

The [development guide](docs/development.md) covers setup, directory layout,
building the tables and checking file hashes.
