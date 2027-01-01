# Software tests and run validation

A source audit checks package contents. Software tests exercise expected behaviour on controlled inputs. A complete scientific run additionally requires admitted observations, the three external scans, the completed notebook and the registered outputs. Keep the evidence for these checks separate.

## Test the installed checkout

Use the active environment at the repository root. Run the origin check before starting the tests.

```bash
python tools/qualify_source_checkout.py --origins-only &&
python -B -m pytest -q -p no:cacheprovider &&
(cd RP1_Project/rp1_gee_ba_scripts/c3 && python -B tests/run_offline.py)
```

Review skipped tests and their prerequisites. The offline Earth Engine suite uses Python and Node.js to check the JavaScript and synthetic data. It cannot confirm that a remote Earth Engine account has the required assets or that a remote export succeeded.

For a separate source qualification, run the following command. It prepares a temporary source tree and checks the editable installation, geography and release tests.

```bash
python tools/qualify_source_checkout.py
```

Use a clean workspace for this check. To retain evidence from an environment qualification, use two fresh paths outside the repository.

```bash
check_root=$(mktemp -d "$HOME/ghana_checks.XXXXXXXX")
python tools/qualify_environment.py --source-only \
  --evidence-dir "$check_root/evidence" --pytest-base-temp "$check_root/pytest"
```

## Check a release independently

Before installation, compare the archive SHA-256 with the digest from the release record. Use `sha256sum` on the downloaded archive and extract it into an empty location. From the extracted project root, run `python -I -B tools/package_clean_source.py audit --staged .`. For a fresh Git clone, use `--checkout .` instead. Check for `PASS` and confirm that the reported source contains no generated outputs or executed notebooks.

The automated tests include malformed records, missing inputs, incompatible geometry, altered checksums and incomplete scan results. A negative test succeeds when the software rejects the invalid case. Review any skipped checks and retain the actual environment and test logs with the software revision.

## Test a non-editable distribution

Use a separate environment with the project dependencies and build tools. Work in a disposable source copy. From `RP1_Project/rp1_analysis`, build and install the analysis wheel.

```bash
python -m build --wheel --outdir dist &&
python -m pip install --no-deps dist/rp1_analysis_v1-1.0.0-py3-none-any.whl &&
python -m pip check &&
python -c "import rp1_analysis_v1; print(rp1_analysis_v1.__file__)"
```

The installed module should resolve inside that environment. Return to the editable source environment for the [notebook workflow](../README.md).

## Interpret scientific run validation

From `RP1_Project/rp1_analysis`, use the run identifier set for the notebook.

```bash
python scripts/validate_run.py --run-id "$RUN_ID"
```

Require `RP1_ANALYSIS_V1_RUN_VALIDATION=PASS` for the complete run. Check the inventory of [32 tables and nine publication figures](outputs.md), including the restricted scan outputs. To inspect an incomplete run, explicitly request partial inspection.

```bash
python scripts/validate_run.py --run-id "$RUN_ID" --allow-partial
```

A partial inspection cannot establish completion.

## Exercise a completed run

An optional regression test copies a validated run and checks whether a modified table fails validation. Allow space for a second copy of the analytical inputs and outputs. From the repository root, use the same `RUN_ID` and limit the run selectors to the test command.

```bash
RP1_EXPORT_REGRESSION_ANALYSIS_ROOT="$PWD/RP1_Project/rp1_analysis" \
RP1_EXPORT_REGRESSION_RUN_ID="$RUN_ID" \
python -B -m pytest -q -p no:cacheprovider RP1_Project/rp1_analysis/tests/test_execution_export_real_run.py
```

For independent review, retain the executable identities, input checksums, statuses and output inventories described in [reproducibility](reproducibility.md).
