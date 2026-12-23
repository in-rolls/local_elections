# Local elections in India

Reservation and election-result data for India's local bodies. Coverage varies
by state, year, and tier; consult the [coverage tables](docs/coverage.md) before
combining records.

For state-level records, the [year-first catalog](docs/year_first_catalog.csv)
lists each table with its record type, office, coverage, row count and source.
See the [export instructions](docs/state_repositories.md#building-the-year-first-collection)
and [state revisions](docs/year_first_revisions.csv). These tables retain each
state's columns. The pooled release below has its own harmonized schema.

Visit the [dataset site](https://in-rolls.github.io/local_elections/) to download
the published edition, check seat coverage by state, year, and office, and copy
its citation.

Download pooled Parquet tables from [GitHub releases](https://github.com/in-rolls/local_elections/releases)
(`pooled_data_*.tar.gz`). Start with the [pooled data guide](data/master/readme.md)
for row units, columns, joins and limitations. Python distributions contain code;
source-evidence archives are separate downloads for auditing and rebuilding.

- [Data dictionary](docs/dictionary.md): column definitions and allowed values.
- [Source survey](docs/sources.md): available sources and acquisition gaps.
- [TCPD–CASI municipal data](data/reference/tcpd/README.md): complete source files, codebook and coverage inventory.
- [Urban election evidence](data/search_log/urban_expansion/reports/urban_election_evidence.md): validated Bengaluru and Chandigarh ward comparisons, source receipts, and remaining collection gaps.
- [Worklist](docs/worklist.md): detected defects, unresolved questions and accepted source limitations.
- [Changelog](CHANGELOG.md): corrections and release changes.

## Remaining work

The same row can trigger several diagnostics. These counts are not estimates
of missing seats and must not be added together.

<!-- worklist:start -->

| | Entries | Rows affected |
|---|---|---|
| [Open gaps](docs/worklist.md) | 100 | 137,269 |
| [Blocked](docs/worklist.md) | 2 | 50,013 |
| [Parked](docs/worklist.md) | 9 | 1,653 |
| [Undetermined](docs/worklist.md) | 46 | 256,878 |
| [Accepted properties of the sources](docs/worklist.md) | 26 | 157,078 |

<!-- worklist:end -->

## Reproduction and verification

State inputs are pinned by revision and SHA-256 in [data/sources.json](data/sources.json).
`INDIA_DATA_HOME` selects the shared input cache (default `~/data`).
[Registered datasets](data/datasets.json) separate pooled inputs from supplemental
exports. Cross-year GP matching belongs to the state repositories.

[MANIFEST.json](MANIFEST.json) records parsed and pooled file hashes and schemas.
Verify a checkout with `python3 src/local_elections/tools/verify_manifest.py`.
[SOURCE_MANIFEST.json](SOURCE_MANIFEST.json) records source evidence and archive
members. Historical source paths resolve through the [relocation ledger](data/relocations.csv);
record IDs remain unchanged when files move.

See the [development guide](docs/development.md) for setup, directory layout,
commands and checks, and the [state repository contract](docs/state_repositories.md)
for ownership and handoffs. Dataset READMEs describe source-specific limitations.

Delhi candidate/winner releases for 2007, 2012, 2017, and 2022, original SEC records, and education-source comparisons are in the sibling [local_elections_delhi](../local_elections_delhi/README.md) collection. Use its audited releases for the documented 2022 vote corrections and unresolved education conflicts. The full [Tanushree Goyal replication deposit](data/reference/goyal_9xpv4i/README.md) is retained here.
