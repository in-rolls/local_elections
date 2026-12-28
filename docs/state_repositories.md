# State repository contract

## Ownership and isolation

A state repository owns its state-specific acquisition rules, parsers, source
manifests, corrections, and published state datasets. The central repository
owns shared tools, nationwide discovery and coverage tracking, harmonization,
and the pooled release. States without a dedicated repository use an isolated
state module centrally until an independent release or maintenance need
justifies a separate repository. Do not create a repository per jurisdiction
merely for symmetry.

A state build must not import another repository's private scripts or require
a particular sibling checkout layout. Shared functionality belongs in a
versioned dependency. LLM execution uses batchlane or the approved provider
integration, not independently maintained provider clients in every state.

Central reads a pinned, manifested state release. It does not silently consume
a moving checkout or independently correct a state's substantive data. A
correction belongs upstream, with the original value and evidence retained.

For an election covered by both official returns and a research roster, the pooled
seat table uses the official returns and preserves their missing fields. The
state repository retains the alternate series and any reconciliation.

## Layout

This table describes a state repository. In the central repository, state-owned
raw, interim, release and discovery directories sit under `data/<state>/`.

| Location | Purpose |
| --- | --- |
| `data/discovery/YYYY-MM-DD/` | Search frames, acquisition experiments, and self-contained evidence bundles not admitted to production. |
| `data/raw/` | Immutable, explicitly registered production source bytes. |
| `data/interim/` | Rendered pages, extraction/OCR outputs, and reproducible intermediate tables. |
| `data/crosswalks/` | Reviewed identifier mappings and explicit correction decisions. |
| `data/release/` | Versioned consumer-facing tables, schema, dictionary, coverage, and manifest. |
| `src/<package>/` | Reusable Python acquisition and parsing logic. |
| `R/` | Reusable R functions where R is the implementation language. |
| `scripts/` | Thin pipeline entry points, not duplicated libraries. |
| `notebooks/` | Exploration, never an undocumented production dependency. |
| `tests/` | Parser, recode, grain, and provenance contracts. |

Use the language-native layout already appropriate to the project. Do not
create empty directories or introduce both R and Python to satisfy this table.
Existing published locations, such as UP's `data/fin/`, are migrated with their
consumers in one coordinated change, not renamed during a production run.

Discovery bundles may retain raw subdirectories alongside their inventories.
That is a research collection boundary, not permission for release builds to
recursively ingest discovery files. Admission to production is manifest-driven.
A preserved source blob can be referenced from more than one manifest without
creating independently maintained copies.

## Naming

Use descriptive lowercase snake_case names. Functions are actions:
`fetch_sources`, `parse_gp_heads`, `read_reservations`. The year-first release rules below apply to election tables. Source tables keep
their names and original values.

Use ISO dates for runs and zero-padded numbers only when script ordering is
meaningful: `2026-09-10/`, `01_fetch_sources.R`, `02_parse_results.R`.
Conventional names such as `README.md`, `Makefile`, and the `.R` extension
remain conventional. Do not force snake_case onto source-language strings or
external identifiers.

Avoid `final`, `fixed`, `new`, `latest`, `misc`, and correction histories embedded
in filenames. Record versions in releases and provenance, not suffix chains.
Do not encode state names repeatedly inside a state repository unless a
consumer-facing asset would otherwise be ambiguous.

These conventions follow the practical naming principles in the
[Tidyverse file guide](https://style.tidyverse.org/files.html) and
[object naming guide](https://style.tidyverse.org/syntax.html#object-names).
The directory and provenance contract here is our project policy, not a
claim that the Tidyverse prescribes this repository layout.

## Year-first releases

State repositories build `data/release/YYYY/<office>_<records>.parquet` and
`data/release/catalog.csv`. A year is the election year. An indirect election can
follow the general election that formed the body. If a state groups those records
by cycle, supply a separate `cycle_year` for the directory and retain the actual
`year` in the catalog. For example, UP's 2005 cycle includes block officials
elected in 2006. Never infer a polling date from a gazette date. Use
`historical/` for undated series such as reservation rounds and `linkage/`
for relationships across years. Leave the catalog year blank in both.

The final Parquet files follow one naming rule. Use the office code and
plural record type in lowercase, separated by an underscore. For municipal
offices spell out the institution in place of `ulb`. An extra file such as
`latest/copy.parquet` fails validation. A state can keep its original
source tables under their original names. The common export is a separate
directory. For example, UP exports
`2005/panchayat_samiti_head_elected_official.parquet` as
`2005/block_head_officeholders.parquet` with election year 2006.

Every final table must have unique column names and four nonempty text
columns matching its catalog entry on every row. The columns are `state`, `body_type`,
`tier` and `record_type`. Dated tables also require `year`. Integer years
and four-digit text are accepted to preserve printed values. If present,
`election_year` must agree. A catalog entry needs a positive row count and
a SHA-256 checksum. Preserve state-specific fields and missing values.

Each catalog row describes one table. Include state, body_type, tier, record_type,
year, coverage (geography and scope), n_rows, path relative to the release, and
sha256. Keep local office names in tier_local where available. Split mixed offices
using the state's documented mappings. A ward can have several seats. Include
the election identifier, seat number and general or by-election distinction
where supported by the source. Document record keys and unknowns in the dictionary.

| body_type | tier and filename prefix |
| --- | --- |
| gram_panchayat | gp_head, gp_vice_head, gp_ward |
| panchayat_samiti | block_head, block_vice_head, block_member |
| zilla_parishad | zp_head, zp_member |
| gram_kachahari | kachahari_head, kachahari_member |
| municipal_corporation, municipal_council, nagar_panchayat | ulb_head or ulb_ward. Replace ulb with the body type in filenames |

The singular record_type determines the plural filename suffix. A seat identifies
a position, a reservation its category in one round, a nomination a submitted
application and a candidate a contest entry. A result describes the seat outcome,
a winner the person elected, and an officeholder the person documented in office.
An affidavit is a filed declaration. A link_candidate is a possible match across
periods. Preserve local distinctions such as senior and junior deputies for review
before pooling. Never turn a missing winner or a NOTA tally into a person's name.

Run the following in the national repository with its environment active.

```sh
python -m local_elections.tools.check_state_catalog ../local_elections_maharashtra/data/release
python -m local_elections.tools.inventory_state_tables ../local_elections_bihar ../local_elections_up
```

The [migration inventory](state_table_inventory.csv) covers existing Parquet
files under data/release at the recorded Git revisions across 12 state repositories.
It excludes CSV files and other roots, including the old Mumbai tree. It is a
snapshot before migration. Rerun the second command with the desired state paths
and use --ref to select a revision. Blank year or tier values mean the scanned
columns yielded no non-null values. A different year flags a review, not a
correction. National checks compare the catalog to paths, hashes, counts and
available data columns. States must also reconcile the rows with the originals,
including exclusions, before switching their consumers.

## Building the year-first collection

The [catalog](year_first_catalog.csv) covers the state releases in
[the revision list](year_first_revisions.csv). Use the indicated Git commit
and a full checkout of each state. The national project supplies the exporter
and pins PyArrow 23.0.1. The exporter reads local files and does no fetching.

For Maharashtra, the [Thane gazette](https://github.com/in-rolls/local_elections_maharashtra/blob/f8b74e8b996aca0049933fe3c35e88c450798fef/data/raw/rti/thane_2017_gazette_62_redacted.pdf)
supports 52 district and 104 block reservations. The [Majalgaon schedules](https://github.com/in-rolls/local_elections_maharashtra/blob/f8b74e8b996aca0049933fe3c35e88c450798fef/data/README.md#majalgaon-2017)
support 674 member entries across 252 wards in 2017 and 80 across 30 wards
in 2018. Include the schedule date when matching council numbers. The state
guide documents the Talewadi discrepancy and dates that differ from the SEC.
The [state guide](https://github.com/in-rolls/local_elections_maharashtra/blob/f8b74e8b996aca0049933fe3c35e88c450798fef/data/README.md#thane-member-register)
also covers the Thane register, Hingoli returns and Loha notices. Thane has
159 member entries and 156 observed categories. [Hingoli](https://github.com/in-rolls/local_elections_maharashtra/blob/f8b74e8b996aca0049933fe3c35e88c450798fef/data/README.md#hingoli-district-divisions)
has 202 district seats and 197 observed categories across four rounds,
plus 404 block seats. The 2017 district reservation table also
contains Buldhana, Thane and Kolhapur. Filter on district and check conflicting seat numbers
before linking the two Hingoli documents. [Kolhapur](https://github.com/in-rolls/local_elections_maharashtra/blob/f8b74e8b996aca0049933fe3c35e88c450798fef/data/README.md#kolhapur-2017)
contributes 67 district and 134 block reservations. Loha has 256 ward
seats across 32 councils. Four seats in two wards have conflicting readings.
The [Loha comparison](https://github.com/in-rolls/local_elections_maharashtra/blob/f8b74e8b996aca0049933fe3c35e88c450798fef/data/README.md#loha-carry-forward-check)
flags Kaudgaon's change from one SC seat in June to zero in August.
[Ratnagiri, Buldhana and Wardha](https://github.com/in-rolls/local_elections_maharashtra/blob/f8b74e8b996aca0049933fe3c35e88c450798fef/data/README.md#ratnagiri-buldhana-and-wardha)
contribute 284 district divisions, 164 district and block reservations
and 593 ward entries respectively. Buldhana block numbers 97–112 are
absent from the scan. Wardha includes four explicitly vacant seats.
Count each office and record type separately. A seat and its reservation
can refer to the same election.

Maharashtra's historical sarpanch table records reservation rounds. Use the
[coverage table and join instructions](https://github.com/in-rolls/local_elections_maharashtra/blob/f8b74e8b996aca0049933fe3c35e88c450798fef/data/README.md#coverage-and-workbook-additions)
to link local body IDs to observed rounds. The [council history table](https://github.com/in-rolls/local_elections_maharashtra/blob/f8b74e8b996aca0049933fe3c35e88c450798fef/data/sec_expiry.md#council-history)
adds dated SEC and Local Government Directory evidence. Its 2021 candidates
require further verification before classifying the election method. The reference list cannot establish
which councils existed in earlier years. Use the SEC seat result for the
reservation applied at election time. A roster entry and an election return
can describe the same place and period.

From the national repository with Python 3.12+ and the pinned PyArrow installed,
run the following for a single state or a collection. Supply an unused destination
outside the state release. Replace the example state paths with your checkouts.

```sh
export PYTHONPATH="$PWD/src"
python3 -m local_elections.tools.export_state_catalog /tmp/one-state /path/to/local_elections_bihar
python3 -m local_elections.tools.export_state_catalog /tmp/two-states /path/to/local_elections_bihar /path/to/local_elections_kerala
```

For the complete edition, set STATE_ROOT to a directory containing the state
checkouts named in the revision list and OUT to a fresh output path. This
example fails on a wrong revision or source catalog before building the collection.

```sh
python3 -m local_elections.tools.build_year_first "$STATE_ROOT" "$OUT"
```

Each state also provides `make year-first OUT=/path/to/new-directory` in the
same Python environment. One state produces a catalog and annual folders.
Multiple states produce a state directory for each with a combined catalog
at the root. The catalog path points into the export. The source_table path is
relative to the corresponding state repository. Do not append the originals to
these tables. Candidates, seats and winners can all concern the same election.

For Maharashtra the annual tables are checked in. Other states keep a small
rebuild recipe in their catalog so an export cannot overwrite a state parser's
inputs. Each JSON where clause requires all fields to match, accepting any of
the listed literal values for each field. An empty object takes every row.
Changing a state's source requires review of its selections and an explicit
single-state export with --refresh to replace hashes and counts. Review
supplements.csv independently. The exporter refuses source gaps, overlapping
selections, or changed cells. A different local tier is preserved as tier_source.
State-specific columns and original missing values remain. Review sensitive
fields such as personal contact information before redistributing any extract.

The [migration inventory](state_table_inventory.csv) enumerated 250 original
Parquet files. The common export uses 156 of those and eight Mumbai CSVs.
The other 94 remain inventoried as supplements in the state repositories.
They include linkage, alternative evidence, mixed urban bodies and historical
records without a reliable election date. Maharashtra's nine undated sarpanch
events remain in its source table. Coverage measures refer to individual
collections. Summing row counts across record types cannot count distinct seats.

## Provenance is part of the data

Every released record must resolve through the following chain:

```text
released row
  -> source observation and transformation
  -> extraction response or parsed source location
  -> immutable source bytes
  -> acquisition URL, retrieval time, and archive capture where applicable
```

A URL alone is not provenance. The same URL can serve different documents.
A PDF filename alone is not a page reference. An archive capture timestamp
is not an election year. A row key is not necessarily a stable geographic ID.

Use a small set of explicit artifacts, not a new provenance service:

- A source manifest records source identity, content SHA-256, original and
  final URLs, publisher, local or durable asset location, and source scope.
- Append-only acquisition receipts record every attempt, UTC retrieval time,
  response status, content hash, archive capture, and any request context
  needed for reproduction. Never record credentials or sensitive headers.
- Extraction records link input hash and page/table/cell or HTML row locator
  to output hash, parser/model version, prompt hash, rendering settings, and
  raw response. Paid attempts retain request IDs, token usage, estimated cost,
  and billing status separately where available.
- Released observations carry a stable observation ID, source ID, source
  locator, raw category/value, normalized value, and unresolved flags. Rich
  extraction metadata may be joined by ID rather than repeated on every row.
- Correction decisions retain old value, new value, reason, supporting source,
  reviewer, and decision time. Never patch raw evidence to match a correction.
- A release manifest pins code revision, input hashes, output hashes, schema
  version, declared grain and keys, row counts, and coverage limitations.

Identity must survive relocation: link by source/observation IDs and hashes,
not by an absolute path on one laptop. Record moves in a handoff ledger. Keep
historical receipts unchanged; update current locators without rewriting the
history of where an acquisition originally occurred.

If a source cannot support page-level or row-level lineage, state the weaker
provenance level explicitly. Do not invent a locator to satisfy the schema.

## Grain and uncertainty

Keep candidates, winner-marked source records, unique seat events, and
reservation assignments distinct. Declare each table's row unit and expected
join cardinality. Missing, conflicting, absent from source, request failed,
and not searched are different states. Unknown reservation is not unreserved.

Retain local office names and reservation categories alongside pooled labels.
Historical district/block names and boundary versions must not be overwritten
with present-day geography. Reviewed crosswalks add mappings, not replacement
history. Conflicting winners stay visible until source evidence resolves them.

## Reproduction and publication

Fetching is the networked stage. Parsing reads saved bytes offline. Release
assembly reads declared inputs and reviewed corrections. A build must not
redownload sources, make paid calls, or select the newest file opportunistically.

Prefer a small Makefile with explicit `fetch`, `parse`, `release-data`, and
`check` targets, using standard language tools and a locked environment.
Declare secrets and external prerequisites; never commit keys. State repos
share contracts, not necessarily identical implementation languages.

Code tests and source-quality gates belong in the release workflow. A local
instruction to skip tests is not evidence that release checks passed; report
what was and was not run. Never publish research output as validated merely
because extraction completed.

Large immutable source bytes and expensive OCR responses belong in durable,
checksum-addressed release assets or object storage when unsuitable for Git.
The repository retains manifests and a documented restore command. A local
cache is not a backup, and an unuploaded bundle is not a published asset.

Retain raw public records as evidence where appropriate, but review access,
licensing, and personal-data exposure before publication. Unnecessary phone
numbers and credentials do not belong in public analytical tables or logs.

## Current UP transition

The 2026-09-10 parallel-search and archive-coverage collections now live in
`local_elections_up/data/discovery/2026-09-10/`. Central retains the handoff
manifest and statewide tracking, not a second mutable copy of those bundles.
Existing UP releases remain in `data/fin/` until the four-wave import contract,
2021 winner conflict, and existing document/page lineage are handled together.
Haryana's active production OCR files remain in place until a safe handoff.

## Linking councils across sources or elections

A link is a claim about the same local body in two specified snapshots.
Start with the complete list on each side. Keep the source ID, printed names,
dates, block and district, including records that remain unmatched. Comparing
two election lists is different from attaching a current directory code to
a historical seat. Splits and mergers need dated geographic evidence.

1. Review the district and block crosswalk first. A block key must be unique
   statewide, such as a district and block pair or a verified block code.
   Give split blocks a common comparison group only with documented evidence.
   Exclude unmapped blocks from automatic matches and count them separately.
2. Where both sources supply independent village IDs, compare the complete
   sets within the reviewed district and block **before comparing names**.
   Use [dated LGD memberships](https://github.com/in-rolls/village_gp_panel)
   and require one known district and block, no shared villages at either
   endpoint, and an exact, unique set on each side. Keep both source dates.
   Two sets looked up from a proposed GP code cannot validate that proposal.
   The last preceding snapshot can support a historical comparison. A later
   file alone cannot establish earlier membership.
3. Combine aliases only with evidence that they denote one council. Preserve
   the original rows. Use common administrative IDs only when both sources
   actually use the same coding system. Then accept unambiguous exact names
   within the block, subject to the same number and qualifier checks below.
4. Compare the remaining councils in both directions. A pair must be each
   other's unique first choice and beat both runners-up by a specified
   margin, including rivals below the score cutoff. Require the same
   geographic evidence when applying the rule to all candidates.
5. Compare section numbers in the printed labels before accepting any
   spelling match. A different number or a conflicting qualifier blocks
   the link. A qualifier or number on just one side requires review.
   A rejected first choice cannot promote a runner-up. Review village
   membership across years when several village names form a council label.
6. Preserve scores, codes, evidence, competing proposals, decisions and
   reasons. Report both linked and unlinked counts at the council and record
   levels by year and district. Check disagreements against the source pages
   and a reviewed sample, including close alternatives and missing targets.
   Candidate names and vote totals stay out of any link used to validate them.

### Shared implementation

Use [council_linkage.py](../src/local_elections/common/council_linkage.py)
with [preclink at f2b8087](https://github.com/finite-sample/preclink/commit/f2b80871df9dde54f802ec72044847abdc78c401)
or a release with reciprocal margins. Pin the dependency for each build.
The module is optional. It does not rebuild or reclassify state releases.

Build and save the name table first using the steps below. Read the
table with `dtype=str, keep_default_na=False`. Supply one row per council
per side, indexed by the source ID, with the printed `english` or `name`,
`expanded_name`, `section_key`, and `qualifier`. Supply a reviewed `block` key unique
within the comparison. Keep the original ID, state, district, block and
snapshot. The preclink wrapper generates `key` from `expanded_name`.
Pass `spelling_key=` to apply a local spelling fold after expansion.
Preclink groups by block, qualifier, numbers and literal letters before
scoring. Unknown or conflicting interpretations stay out of automatic
expansion. After scoring, the shared check allows a single edit in one
aligned word only when both spellings contain at least five letters. Each
other word must agree. Short words must agree after documented expansions.
An exception requires review, even with a high whole-name score. The
following values illustrate a sensitivity check.

```python
from preclink import StringComparison
from local_elections.common.council_linkage import propose_councils

proposals = propose_councils(
    left, right,
    comparisons=[StringComparison("key", algorithm="jaro_winkler")],
    min_score=0.90, margin=0.05,
)
```

`candidate` means the pair passed this screen. `review` means information is
missing on one side. `conflict` means the two records disagree. Unselected
inputs do not appear in the proposals. Join back by source ID for coverage.
For exact links, pass the same paired fields with `_left` and `_right` suffixes
and columns `left_index` and `right_index` to `check_council_pairs`.

States own spelling variants, directions, settlement suffixes, number
conventions and validation thresholds. Decimal digits compare across scripts.
Enable `roman=True` only where standalone I through XX designate sections.
For example, an initial I can abbreviate a place name. An abbreviation
containing a printed zero can also require local review. Calibrate on local
records before using any threshold in a release.

For example, the [UP 2021 crosswalk](https://github.com/in-rolls/local_elections_up/blob/15618681f8498482549af87a048b97e24b7d8f2b/data/manual/crosswalks/active/up_2021_lgd_gp_xwalk.parquet)
links `up2021__51060` (मंझरिया 1, Bharohiya block) to 66566 (Manjharia2).
The spelling score is 0.944. The different numbers warrant source review
before accepting the link or changing either printed name.

### What is in parentheses?

Keep the printed labels. A single letter can identify a direction, a
settlement, a section or another place. In the Local Government Directory
(LGD), Bihar's Andhratharhi (N), code 97147, has उत्तर in the Hindi label.
Maharashtra's Bori(N), code 180306, has नाईक in Marathi. The former means
North. The latter is Naik. Never expand N across an entire state by default.

For two registers in the same reviewed blocks, `propose_abbreviations(left, right)`
in [council_qualifiers.py](../src/local_elections/common/council_qualifiers.py)
returns candidate pairs and the printed prefixes, longer forms and competing
IDs. Each input has `id`, `state_code`, `district`, `block`, `english` and
`local`. Require a proper prefix in the same position in both scripts.
One-letter initials require identical remaining words. For longer prefixes
only one remaining word in one script may differ by one edit, with at least
five letters in each spelling. Numbers and Roman sections cannot serve as
abbreviations. Even an English rival with no translation can block the pair.
A state must still check conflicting qualifiers, geography and prior claims
before accepting a proposal. Keep the expansion specific to the source pair.

See the [expansions by council](qualifier_expansions.csv) and [dated village receipts](qualifier_villages.csv).
The [state rules](council_qualifiers.csv) require an English form and a
corresponding local form. The [individual expansions](council_expansions.csv)
bind one LGD code to both printed labels and a village receipt. These rows
were selected by reading the local suffix and checking its longer spelling
against the village name. Each must still have the same village ID and
spelling in all eight dated maps, including both 2020 observations. A village name alone is insufficient.

Reproduce with the [LGD register](https://github.com/in-rolls/lgd/blob/e1042d9261256ed8d217b8c12dc76b4a35d1b6ed/data/release/lgd_gram_panchayats.parquet)
and the [village panel](https://github.com/in-rolls/village_gp_panel/tree/d218f7b66500435d002faadd8322723080ef6154).
The panel Parquet SHA-256 is
`6d56dc03cbe3094ead40054a1f1ce4a727aba2aa99c05ff769e676d7fcb0baee`.

```sh
mkdir -p dist
git -C ../lgd show e1042d9261256ed8d217b8c12dc76b4a35d1b6ed:data/release/lgd_gram_panchayats.parquet > dist/lgd.parquet
PYTHONPATH=src python -m local_elections.common.council_qualifiers dist/lgd.parquet dist
PYTHONPATH=src python -m local_elections.tools.expand_council_qualifiers \
    dist/parentheticals.csv ../village_gp_panel/data/release/village_gp_memberships.parquet --register dist/lgd.parquet
cmp dist/qualifier_expansions.csv docs/qualifier_expansions.csv
cmp dist/qualifier_villages.csv docs/qualifier_villages.csv
```

- `parentheticals_by_state.csv` counts all 258,778 distinct councils in
  the file. `parentheticals.csv` preserves 4,353 with a parenthesis in
  either label, including malformed examples.
- `qualifier_expansions.csv` is keyed by LGD code. It covers 2,289 English
  labels ending in a single parenthesis group with one to three Latin
  letters after ignoring spaces and periods. Some are already words.
  `local_label` (364) indicates a supported state rule and
  `local_and_village` (20) a reviewed individual expansion. All other
  rows have a blank expansion. Keep ambiguous, conflicting, unmatched
  and single-script forms available for review.
- `qualifier_villages.csv` gives dated evidence, including competing forms.
  We search for a village under the same council with an identical folded
  English stem and a longer last word containing the letters in order,
  starting with the same initial. A `village_lead` (281) needs review.
  `review` flags a disagreement between a state rule and the village
  evidence. These comparisons cannot establish a historical election link.

### Comparing qualified names

The command with `--register` writes `dist/council_names.csv`. Each of
258,778 rows retains the original English and local labels, source code,
expansion, evidence, and the actual `expanded_name` to compare. It also
covers standalone suffixes outside parentheses. The Hindi labels चमथा-१,
चमथा-२ and चमथा-३ corroborate Chamatha One, Chamatha Two and Chamatha Three.
The matching form spells out terminal section numbers 1 through 20
in English even when the stem is in another script. For example,
`expanded_local` gives चमथा Two. These are comparison strings. Cite the
original label. Keep `section_key` and `local_section_key` as strings
with all numbers in order, separated by `|`. For example, 07 - Kairu 02
has key `7|2`. An existing word such as Ten supplies no numeric evidence.
The pair check uses the local key when the English key is empty.
Conflicting nonempty keys within either register or across the pair
block the match, even when the expanded English names agree. A number
on only one side of the pair requires review. Larger codes such as
Khanpur (114) and leading serials retain their printed form.
Only convert Roman sections automatically when the local decimal sequence
agrees. There are 37 such records. A literal I remains distinct from II
even where the reading is unknown. Preserve A and B in A. Kodur and
B. Kodur. Likewise Delhi (S) and Delhi (N) cannot compete. An absent
marker on one side requires review. A missing expansion is not permission
to delete the marker.

For another register use `name_table` in [council_qualifiers.py](../src/local_elections/common/council_qualifiers.py)
with one state's rules and columns `state_code, district, block, id, english, local`.
Supply reviewed geographic keys and one row per council per snapshot. The
parser recognizes terminal forms with and without parentheses. An unknown,
compound or conflicting ending stays out of this comparison. The local
column must have a local-script base and suffix. Duplicated English cannot
supply the second reading.

Save one table per source and read it back with strings and empty fields
intact. For LGD only, pass the reviewed table filtered to that register
as `reviewed=`. Its IDs and both printed labels must agree. The SEC uses
its own namespace. Identical numbers across registers imply no link.

Run `propose_qualified(left, right, min_length=5)` on the saved rows with
RapidFuzz 4.0.1. The state, district, block, qualifier and printed numbers
must agree before spelling is compared. At least one base must match
word for word. In the other script allow at most one edit to one word,
and only when both versions of that word have at least five letters.
Vowel signs count when computing edits but do not increase the letter count.
Word boundaries are preserved. A change from Pa to Ka fails even after a
long identical stem. Every proposal that shares either endpoint with
another proposal is marked contested. Retain the inputs to count unmatched
councils. This optional comparison does not modify any state crosswalk.

Set `include_plain=True` to compare the whole register in the same pass.
Unqualified names compare only with each other using the printed words
and a local label with at least one non-ASCII letter. Unresolved one-sided
expansions and conflicting interpretations stay out. Count competitors
before removing councils that already have a code.

### What does an abbreviation mean in this register?

Start with the [election labels and supporting rows](election_expansions.csv).
For example, the suffix म0 in यजुआर म0 in Bihar in 2006 has the full form
मध्य in 2021. In Uttarakhand, किनाथ म0 in 2019 has मल्ला in 2008.
The [state rules](election_suffixes.csv) list possible readings. To use
one, the register must show exactly one permitted full spelling for
the same stem, state, district and block. Ignore case and extra spaces
in these keys. Never use a generated transliteration, a previous link,
or another expansion as the full spelling. A year from the future is
permitted in this retrospective comparison. A historical prediction
would need a cutoff.

The statewide rules for bilingual directory entries still require the
local spelling. LGD 181411 prints Chikhali (Bk) and चिखली बु, supporting
Budruk. The same block has 181413 Chikhali (Kh), supporting Khurd, and
181412 Chikhali (E), which stays literal. A bare B cannot stand for
Budruk everywhere. The Maharashtra single-script rules are available
for registers with a printed full form. The national master files do
not contain Maharashtra election labels.

There is a separate test for terminal Roman I through IV. Require
sections 1 and 2 (Roman or decimal) under the same stem, geography,
year and election type, with no competing single-letter endings.
For example, LGD 28494 Kairu-1 supports reading 28495 Kairu-Ii as
Kairu Two. Kairu-2 also expands to Kairu Two. Both have key `2`.
Do not infer that Kairu (K) is Kairu One. Preserve leading
numbers because some states use them in place names.

Run from a checkout with the master files in Git and a sibling LGD
checkout containing commit `e1042d9261256ed8d217b8c12dc76b4a35d1b6ed`.
This fixes the comparison to the bridge before the
[district fallback correction](https://github.com/in-rolls/lgd/pull/1).

```sh
PYTHONPATH=src python -m local_elections.tools.compare_election_names ../lgd
diff docs/election_name_counts.csv dist/election_name_counts.csv
diff docs/election_expansions.csv dist/election_expansions.csv
diff docs/changed_name_pairs.csv dist/changed_name_pairs.csv
diff docs/name_checks_by_state_year.csv dist/name_checks_by_state_year.csv
```

- [State counts](election_name_counts.csv) cover the GP head, vice head,
  ward and village court rows in all 16 master files. Two files have
  no eligible rows. Of 1,962,387 source rows, 1,208 have no printed
  council name. The rest give 595,513 distinct combinations of state,
  year, election type, district, block, GP number and name. These are
  labels. Counting them as distinct councils would overstate coverage.
- `dist/election_names.parquet` uses the smallest contributing row ID
  as the label key. `dist/election_name_rows.parquet` maps every named
  source row to that key. The review CSV includes 109 Roman and 700 decimal expansions,
  17 supported word expansions and 68 unconfirmed abbreviations from
  the vocabulary. It also includes the four unchanged counterparts
  of changed names in collision groups. Review all 82 flagged labels
  before linking. Different GP numbers can share a printed name.
- `dist/directory_names.parquet` contains all 258,778 LGD entries.
  The same-block series rule adds 995 readings to the 37 supported by
  local digits. It is separate from the bilingual register above.
- [All pair counts by state and year](name_checks_by_state_year.csv)
  compare the same endpoints across seven states with cross-year links
  and twelve with LGD links. The LGD rows use the pinned bridge above.
  The year is the left endpoint. `dist/name_review.parquet` retains both
  printed and expanded labels for every result outside `same` and
  `one_edit`. This includes missing or different numbers, cases in which
  two printed directory labels disagree on the number, and expansions
  that merge distinct labels. Compare numbers before checking whether
  the scripts allow a spelling comparison. Across 429,229 pairs, 198
  have different numeric sequences on the two sides (`number_conflict`,
  e.g. मंझरिया 1 and MANJHARIA2). Another 30,982 have a number on
  only one side (`one_sided_number`, e.g. हरपुर and 01 - HARPUR).
  Inspect the printed labels. A zero can be part of an abbreviation
  and a leading number can be a list position. Neither flag establishes
  an incorrect link. Two further pairs have conflicting numbers within
  the directory itself (`directory_number_conflict`).
- [Changed pairs](changed_name_pairs.csv) shows the 460 pairs with a
  changed input among 100,619 cross-year links and 328,610 accepted
  directory links. The comparison reads the saved tables. It checks
  numbers and initials before allowing one edit in one long word.
  Seven pairs that originally agreed have an expansion on only one
  side. They need consistent evidence before a number can be compared.
  Fifteen pairs newly agree, including Rahroda Kl. where the other
  endpoint supplied the expansion (`used_other_endpoint`). Agreement
  here measures spelling only. No new link is made.
- `dist/reused_lgd_codes.csv` lists both source rows for each of the
  3,984 accepted codes reused within a state and year in the pinned
  bridge. This check is independent of any spelling change.

### Does a direction change position?

The same command writes [direction_pairs.csv](direction_pairs.csv).
It compares `South, Delhi`, `Delhi, South` and `South Delhi` as the same
stem (delhi) and direction (south). It keeps the order of every other
word and requires identical numbers. It accepts one compass word at an
edge from the English, Hindi or Tamil forms in
[council_qualifiers.csv](council_qualifiers.csv). It does not translate
between languages or guess what an initial means. Only opposite word
orders enter the table.

Read each row as a comparison to review. The table uses three comparisons.

| Sources A and B | Identifiers and geography | Result |
|---|---|---|
| Election and election | Label IDs within the same printed state, district and block | 17 pairs across Bihar elections |
| Election and LGD | Election row ID and LGD code in a mapped district and block | 30 previously unmatched rows pointing to 19 codes |
| LGD and LGD | Two LGD codes in the same directory district and block | One collision in Khagaria, Bihar |

The election-to-LGD check uses the published block crosswalk for GP heads.
Ignore capitalization and outer spaces in the administrative keys, e.g.,
PATNA and patna. Normalize Unicode to NFC to compare equivalent encodings
of letters such as ड़. Keep the original strings in the table.
The district and block columns contain LGD codes when LGD is involved.
The directory year refers to its snapshot. The `contested` fields flag
more than one ID with the same key in the same geography and year.
`is_accepted` describes the election row's existing link. `target_in_use`
checks whether any accepted link already claims the proposed code in
that election year. Blank fields are inapplicable.

The 30 proposals cover Bihar in 2001 (12), 2006 (5), 2011 (4) and
2021 (8), plus Andhra Pradesh in 2020 (1). All proposed codes were free
in the relevant year. Thirteen proposals rely on approximate block names.
The directory itself assigns different codes to
मरर उत्तर (96727) and उत्तर मरर (96740) in block 1818. The comparison
leaves both entries intact and never updates a link.

The LGD build applies direction reordering only after its earlier passes.
It counts distinct source IDs and directory codes before removing occupied
entries. A unique pair must also have two free endpoints. Compare
`code_a` and `code_b` on election-to-LGD rows with the bridge's
`row_id` and `lgd_gp_code` for `unique_direction_order_within_block`.
The 17 cross-year comparisons are outside that bridge.
