# Contributing

Keep the scientific methods and data checks consistent with the study configuration. Document and test any proposed methodological change.

Follow the [source checks](README.md) on a fresh
copy before editing. Package and audit a fresh external stage after changes.
Do not recalculate checksums to authenticate unreviewed edits.

Follow the [environment instructions](README.md) in a dedicated Python
3.13 environment. Conda installs dependencies, including requests and pyshp.
From the verified root, use the configured local installer.

```bash
python -I -B tools/install_local.py &&
python tools/qualify_source_checkout.py --origins-only
```

All four package origins and `rp1_ba_contracts.c3` must identify the current
checkout. See [Archive integration](docs/firms.md) for the
native producer layout and workflow commands.

## Tests

From the repository root:

```bash
python -m pytest
```

The root test configuration includes geography, active-fire panels, the
analysis notebook and the embedded Archive producer. Keep fixtures self-contained;
source validation tests must derive expectations from supplied inputs and
contracts. Validate ZIP byte parity, required coverage and empty-year semantics,
acceptance/QA tampering, and transactional publication failures when changing
Archive intake.

Fresh-release processing follows `geo`, `consolidate-ba`, then Stage 3
`archive-plan`, `archive`, `archive-admit` and `firms`. The default workflow selects `build`, owns the
producer run directory and explicitly acquires/prepares the raw NASA inputs.
`geo` prepares and stages boundaries; the consumer's `data/raw/` must be
literally empty in the source ZIP. `existing` mode validates a whole Archive
through the current API and QA without mutating its source. Optional `bundled`
mode requires separately available admitted inputs, including their original
recorded source authority where applicable. Preserve original source generation
identity separately from current validator identity. Manual curated
plan/stage/activate is an optional curated-input interface.

## Release qualification

Use the repository-owned qualifier with an evidence directory outside the checkout:

```bash
python tools/qualify_environment.py --source-only --evidence-dir /path/to/external/rp1_qualification_evidence
```

The qualifier verifies the operational editable checkout, reconstructs the governed clean source projection defined by `RP1_Project/rp1_analysis/config/qualification_contract.yml`, runs the pytest and independent method-reference checks, builds clean wheels and verifies a fresh isolated installation. The source-only scope defers analytical-input validation to the actual handoff. It records Node.js and runs the pinned c3 offline suite explicitly. Missing Node.js or a c3 check failure blocks source qualification. Python 3.13 and Node.js 24 are declared in `environment.yml`. The lightweight `rp1_ba_contracts` package ships in the analysis wheel, and projected and isolated checks verify its import origin. Do not weaken repository-hygiene tests to accommodate generated editable/build metadata in the operational checkout.

Qualification builds all four package wheels. The embedded Archive's reviewed
`tools/package_source.py` literal `SOURCE_FILES` list governs both the root clean
release and qualification projection. Keep its source/configuration/tests and
pinned `data/reference` geography; exclude acquired raw files, generated
metadata/output and credentials. The root release retains source geography
references and `downloads/c3_release`, but excludes all pre-populated consumer
raw inputs and generated consumer metadata. Do not use placeholder files in
the declared empty raw directory or alter working datasets during packaging.
Report targeted checks, skips and
full qualification separately; none establishes scientific release completion.

## Optional development quality checks

Black, Ruff and mypy are optional contributor aids, not release acceptance gates. When the configured development tools are installed:

```bash
ruff check geo_data_prep/src geo_data_prep/tests RP1_Project/rp1_mv_firms_panels/src RP1_Project/rp1_mv_firms_panels/tests RP1_Project/rp1_analysis/src RP1_Project/rp1_analysis/tests RP1_Project/rp1_analysis/scripts
black --check geo_data_prep/src geo_data_prep/tests RP1_Project/rp1_mv_firms_panels/src RP1_Project/rp1_mv_firms_panels/tests RP1_Project/rp1_analysis/src RP1_Project/rp1_analysis/tests RP1_Project/rp1_analysis/scripts
mypy RP1_Project/rp1_analysis/src/rp1_analysis_v1
```

Do not change scientific configuration or data values merely to obtain a passing test or preferred result.
