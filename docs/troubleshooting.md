# Troubleshooting

Stop at the first failing command. Keep its output, run identifier and active configuration. Preserve the affected directory until the cause is clear. Remove access keys and notebook tokens from any shared log.

## Filesystem or environment failures

From the repository root, identify the active filesystem, free space and interpreter.

```bash
findmnt -T .
df -h . /tmp
python -c "import sys; print(sys.executable)"
python -I -B tools/check_workspace.py
```

A package audit checks the files supplied. The workspace probe separately checks whether processing can create, change and replace files. A `chmod` failure on a WSL drive mount can occur even when reading files succeeds. First try extracting a fresh copy under a short path in the Linux home directory. Repeat the source audit and workspace probe there. A pass isolates the issue to the mounted workspace. Use the passing location or ask the drive administrator to review permissions and mount settings. Avoid running the analysis as root.

If imports resolve elsewhere, activate the intended Conda environment, reinstall from this checkout and run the [environment checks](environment.md). If JupyterLab uses another interpreter, register the kernel again from this environment and select **Python (Ghana Fire Dynamics)**.

## Processing or analysis failures

| Symptom | Action |
|---|---|
| Geography comparison fails | Check the source hashes, coordinate reference systems, district identifiers and [geometry diagnostics](geography.md). Preserve the reference files. |
| Missing or inconsistent burned-area delivery | Check years, zones, reporting levels and both fixed-area definitions against the [export layout](earth_engine.md). |
| FIRMS request fails | Check [key status](firms.md), source dates, connectivity and the reported request limit. Retain the download records. |
| Zero FRP warning | Trace contributing source observations in the [diagnostic tables](frp_method.md). Check whether the monthly value enters the model. |
| Input identity mismatch | Confirm the correct inventory, workflow run and configuration. Recreate the handoff in a fresh copy if files differ. |
| `EXTERNAL_RESULTS_REQUIRED` | Complete the three [SaTScan models](satscan.md). Check each output prefix and native result family before resuming at 04-02. |
| Partial or inconsistent scan results | Compare each parameter file with its own input paths, dates and model. Preserve the failed run. Use a fresh run if model files or results need replacement. |
| Table or figure deferred | Inspect the publication registry and scan statuses. A partial inspection cannot certify a complete run. |
| Presentation export fails | Select the matching `_close` directory and a fresh destination. Check the requested figure identifier with `--list`. |

For an independent repeat, retain the original source records, use a clean checkout and choose a new run identifier. See [reproducibility](reproducibility.md) to reuse verified observations.
