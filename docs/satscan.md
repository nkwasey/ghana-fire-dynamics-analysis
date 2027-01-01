# Space-time scans with SaTScan

Run SaTScan 10.3.3 at the notebook pause after 04-01. The three models use the same district identifiers and monthly calendar. Each model has its own eligible population and input files.

| Parameter file | Cases and population at risk | Time window |
|---|---|---|
| `MCD64A1_POISSON_PRIMARY.prm` | Monthly mapped burned pixels and fixed BA2001 burnable area | January 2001 to December 2024 |
| `VIIRS_STP_PRIMARY.prm` | Primary VIIRS detections, conditioned on spatial and temporal margins | February 2012 to December 2024 |
| `MCD64A1_POISSON_GT50.prm` | Same Poisson design restricted to districts with more than 50 km² of fixed burnable area | January 2001 to December 2024 |

The threshold uses full-precision area before file formatting. A district with exactly 50 km² is excluded. The reference inputs contain 250, 249 and 231 districts respectively.

## Run the models

From the analysis directory, find `out/runs/<run_id>_sec/04_secondary_concentration/satscan/`. Each subdirectory and its parameter file share a name. A `.cas` file contains monthly cases and a `.geo` file contains locations. Only the Poisson models use `.pop` for exposure.

**Desktop route.** Open each parameter file in SaTScan. Check the listed inputs and the output prefix. The prefix should point into that model’s own `results/` directory. Keep the supplied settings. If using Windows SaTScan with WSL, locate the corresponding directory in Windows using the same project files. Do not create a second copy of the run. Start the analysis, wait for completion and repeat for the other two files.

**Bash batch route.** Use this alternative before opening any model on the desktop. In a separate terminal, change to `RP1_Project/rp1_analysis`. Set `RUN_ID` to the identifier displayed by the notebook. Set `SATSCAN_BATCH` to the absolute path of your native Linux batch executable. The commands stop at the first failed model.

```bash
read -r -p "Notebook run identifier: " RUN_ID
read -r -p "SaTScan batch executable: " SATSCAN_BATCH
(
  set -eu
  test -n "$RUN_ID"
  SCAN_ROOT="out/runs/${RUN_ID}_sec/04_secondary_concentration/satscan"
  for model in MCD64A1_POISSON_PRIMARY VIIRS_STP_PRIMARY MCD64A1_POISSON_GT50
  do
    (cd "$SCAN_ROOT/$model" && "$SATSCAN_BATCH" "$model.prm")
  done
)
```

Run only one route per model. To record the executable and invocation for a strict evidence export, use the [recorded execution procedure](reproducibility.md) from the start.

## Integrate the results

Retain all native files, including the main report, `<prefix>.col.txt`, `<prefix>.gis.txt` and `<prefix>.llr.txt` with the simulation maxima. All three models require these maxima for a complete analysis. Return to the live notebook and run 04-02. It verifies the primary models before matching the restricted results to the baseline. Require `RESULTS_VALIDATED` for the two primary models and a successful restricted scan before Sections 90 and 99. Missing results can produce `EXTERNAL_RESULTS_REQUIRED`. Inspect the failed model if validation stops.

## Read the scan records

Section 99 records all three models in the canonical gate and `M_NOTEBOOK_EXECUTION.json`. A complete run reports two primary models (`primary_validated_model_count`), one restricted model (`restricted_validated_model_count`) and three in total (`total_validated_model_count`). The secondary registry covers the primary models only, so `secondary_validated_model_count` remains two. The run validation report uses the same three counts.

Each entry in `scan_outcomes` gives the validation state, number of significant clusters and evidence for that model. `RESULT_FILES_ONLY` means the native results passed validation. `RECEIPT` also identifies a recorded external invocation. Both routes leave `satscan_execution_performed` set to `false` because the notebook validates the files and the operator runs SaTScan separately.

## Interpret the results

All three scans use circular windows, a maximum of 12 months, 999 Monte Carlo replications and high-activity clusters. The maximum spatial window is 50% of exposure for Poisson and 50% of cases for the permutation analysis. The VIIRS observed-to-expected ratio describes conditional concentration. Only the Poisson analyses report an exposure-based relative risk.

T3, S6 and F6 describe the primary results. S21–S24 compare the restricted and primary Poisson scans. Windows match on dates and retained district membership. Recurrence counts significant cluster memberships. A district can change membership even when its local case counts are stable.

See the [scan specification](../RP1_Project/rp1_analysis/docs/Secondary_Analysis_Contract.md) and [SaTScan software](https://www.satscan.org/download_satscan_for_linux.html).
