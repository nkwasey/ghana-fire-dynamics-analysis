# Reproducing a study run

Record the release or Git commit, source checksum, software environment, run identifier and selected configuration. Keep each input inventory and run manifest with the results. Preserve the random seeds and simulation settings in the [analysis configuration](../RP1_Project/rp1_analysis/config/analysis_contract.yml) and the realised settings in the run metadata. Retain the native simulation files from SaTScan. A matching software version alone cannot establish that two runs used the same observations.

## Choose the source of observations

| Route | Starting point | What can be reproduced |
|---|---|---|
| Fresh FIRMS acquisition | [README](../README.md), Stage 1 | The full processing method, using data available on the retrieval date |
| Verified FIRMS archive | [Existing archive instructions](firms.md), before Stage 1 | The processing method with the archived source observations |
| Verified analytical inputs | Input admission below, after installing the software | The notebook analysis using the supplied panels, boundaries and evidence |

A new download may differ from an archived record. Compare annual file identities and acquisition dates before attributing changes to the analysis. Keep the [FRP diagnostics](frp_method.md) when reviewing zero or missing values.

To regenerate the [monthly totals and time series](firms.md#read-the-monthly-totals-and-figures) and the [geographic comparison](geography.md), choose one of the two FIRMS routes. Run Stage 3 in a fresh checkout with a new run identifier. Admitting analytical inputs alone does not repeat these processing steps.

For an analytical input package, use a fresh audited checkout. The source root must contain `RP1_Project/rp1_analysis/data/input_sha256.json` and the original relative paths of all files cited in the inventory and panel manifest. Keep the source package separate from the destination. From the repository root, set a fresh identifier and enter the absolute path of the extracted package.

```bash
export RUN_ID=ghana_fire_dynamics
read -r -p "Analytical input package root: " INPUT_ROOT
python tools/admit_analysis_inputs.py --source-root "$INPUT_ROOT"
```

Continue at Stage 5. Resolve any checksum, input or schema failure before analysis.

## Record a complete execution

Use this route if you need a saved notebook with cell outputs and an execution record for each scan. Start after the input checks and kernel registration in Section 8.1 of the [README](../README.md). Stay in `RP1_Project/rp1_analysis` with the environment active. Choose an unused `RUN_ID` and use the same Bash session throughout. Do not open JupyterLab or run the three models manually for this identifier.

### Prepare the scans

Use the native Linux batch executable for SaTScan 10.3.3 when working in Linux or WSL. The recorded commands pass Linux file paths to the engine. For a Windows desktop run, follow the interactive instructions in the README.

```bash
read -r -p "Absolute path to the SaTScan batch executable: " SATSCAN_BATCH
(
  set -eu
  test -n "$RUN_ID"
  [[ "$SATSCAN_BATCH" == /* && -f "$SATSCAN_BATCH" && -x "$SATSCAN_BATCH" ]]
  rp1-analysis satscan prepare --run-id "${RUN_ID}_sec"
)
```

Check the [three model directories](satscan.md) and the preparation status. Resolve any failure before continuing.

### Run the models and the notebook

This block stops if a model or the notebook fails. Each scan records the program identity, input hashes, console logs and native results. Keep the failed run for diagnosis. Use a fresh identifier if a model has already written results or a failure record.

```bash
(
  set -eu
  test -n "$RUN_ID"
  for model in MCD64A1_POISSON_PRIMARY VIIRS_STP_PRIMARY MCD64A1_POISSON_GT50
  do
    python scripts/execute_satscan_with_evidence.py \
      --secondary-run-id "${RUN_ID}_sec" --model-id "$model" \
      --executable "$SATSCAN_BATCH"
  done
  python scripts/execute_notebook.py --run-id "$RUN_ID" --kernel ghana-fire-dynamics
  python scripts/validate_run.py --run-id "$RUN_ID"
)
```

Require `RP1_ANALYSIS_V1_RUN_VALIDATION=PASS`. The executed notebook and `M_NOTEBOOK_EXECUTION.json` are in `out/runs/${RUN_ID}_close/99_closeout/`. The notebook copy should contain all 14 executed code cells.

### Export and check the evidence

Choose a fresh location outside the repository. Keep the manifest digest printed by the export in a separate record.

```bash
EVIDENCE="$HOME/evidence_${RUN_ID}"
python scripts/export_execution_evidence.py --run-id "$RUN_ID" --output-dir "$EVIDENCE" &&
python scripts/export_execution_evidence.py --output-dir "$EVIDENCE" --validate-only
```

Require `QUALIFIED_EXECUTION_EVIDENCE` and an empty `limitations` list. The manifest identifies the notebook and all three observed invocations. For a subsequent integrity check, use the digest saved at export time.

```bash
read -r -p "Saved SHA-256 digest: " DIGEST
python scripts/export_execution_evidence.py --output-dir "$EVIDENCE" \
  --validate-only --expected-manifest-sha256 "$DIGEST"
```

### Retain evidence from an interactive run

If the run used manual scans or lacks a controlled notebook snapshot, export with `--allow-declared-limitations` to preserve the evidence available. A validated bundle with `DECLARED_LIMITATIONS` lists what could not be observed. A later export cannot recreate missing records. Keep the original study and start a separate recorded run only if you need those records.

Keep the execution records separate from the source release. Review paths, logs, permissions and source-data terms before sharing. See [testing](testing.md) for a check that rejects changes to validated output files.
