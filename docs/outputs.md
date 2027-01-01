# Finding and interpreting outputs

Begin in `RP1_Project/rp1_analysis/out/runs/`. Select the directories with the same run identifier. The suffix `_sec` identifies the space-time scans, `_pub` contains publication outputs and `_close` records the completed run. Look under `90_integrated/` in the publication directory for the output registries. Use the paths recorded there to locate individual files.

For intermediate fire detections, see the [monthly totals and figures](firms.md#read-the-monthly-totals-and-figures). The two spatial levels describe the same observations.

## Main tables and figures

| Identifier | What to look for |
|---|---|
| T1 | Summary of the five zonal fire regimes |
| T2 | Adjusted odds of mapped absence in VIIRS-positive months |
| T3 | Significant clusters in the two primary scans |
| F2 | Zonal and district long-run burned-area rates |
| F3 | Signed district departures and Local Moran classes |
| F4 | Annual zonal rates and fitted Sen trends |
| F5 | Cross-product agreement, geography of mismatch and adjusted associations |
| F6 | Recurrence of significant cluster membership |

The author supplies the study-area map (Figure 1) separately. Each generated publication figure has supporting data and a manifest. Consult `T_RESULT_REGISTRY.csv` to trace reported estimates. A blank source figure can indicate that a result appears only in a table.

## Supplementary material

| Identifier | Contents |
|---|---|
| S1–S3 | Eligibility, district measures and national and local spatial statistics |
| S4 | Annual rates, trend estimates and adjusted tests |
| S5 | Product correspondence, model diagnostics, estimates and standardised probabilities |
| S6 | Primary scan results, members, settings and coordinate sources |
| S7–S9 | District burnable area, its distribution and mapped-rate variability |
| S10–S12 | Effect of burnable-area thresholds on national summaries, zone dispersion and district ranks |
| S13–S17 | Slope intervals, calibration, simulated detection, target attainment and simulation settings |
| S18–S20 | VIIRS confidence classes, sensitivity to confidence rules and annual processing records |
| S21–S24 | Restricted scan comparison, clusters, recurrence and matched windows |
| S25 | District identification and supporting measures for two examples |
| FS1–FS2 | Monthly zonal climatology and district seasonality |
| FS3 | Sensitivity to fixed burnable area |
| FS4 | Slope uncertainty and simulated detection |

The four quality assurance tables cover source evidence, exclusions, reconciliation and diagnostics. Find them by the identifiers `QA_C3_EVIDENCE`, `QA_C3_EXCLUSIONS`, `QA_C3_RECONCILIATION` and `QA_C3_DIAGNOSTICS`.

A complete run contains 32 tables and nine generated publication figures. If any item is deferred, read the scan status and [troubleshooting guide](troubleshooting.md). The [presentation figures](presentation_figures.md) are a separate export.

See the [analysis output guide](../RP1_Project/rp1_analysis/docs/Output_Guide.md) for detailed reading notes.
