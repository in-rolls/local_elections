# Working on this data repository

This is a point-in-time data collection. Follow the [data-repository policy](https://github.com/soodoku/data-repos#maintenance-policy).

- Preserve sources, collection dates, provenance, schemas and reproducible parsing commands.
- Run the affected parser tests once when code changes. Check schemas, keys, missingness and source/output hashes when data change. Review documentation edits directly.
- Keep full-data validation, reprocessing, scraping and publication explicit. Do not run them for routine edits or repeat successful checks without a relevant change or failure.
- Do not add blanket CI, recurring dependency checks, version matrices, Docker/VM checks, pre-commit, Preen or package-release scaffolding. These collections do not need continuous package maintenance.
- Use the existing environment and standard tools. Install missing dependencies only for the checks needed by the current change; do not provision a matrix of environments.
- Ask when source meaning or credentials are unclear. Check official documentation for API questions. Preserve unrelated work and never infer substantive data values to make a check pass.

## Year-first election catalogs

This repository owns office definitions and record types. Read
`docs/state_repositories.md`, `common/canon.py` and `tools/check_state_catalog.py`
under `src/local_elections/` for the rules. Preserve local office labels.
Test both accepted and rejected mappings when changing the vocabulary.
Run `PYTHONPATH=src python -m pytest -q tests/test_state_catalog.py tests/test_export_state_catalog.py`.
The Election catalog workflow checks the published index and synthetic exports.
Rebuild from pinned state commits before changing the published edition.
Update the validator commit in state workflows when adopting new rules.
