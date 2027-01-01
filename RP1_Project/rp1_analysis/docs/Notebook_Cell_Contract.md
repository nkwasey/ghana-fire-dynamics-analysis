# Analysis notebook

Open [ghana_fire_dynamics_analysis.ipynb](../ghana_fire_dynamics_analysis.ipynb) from the analysis directory with the kernel and run identifier selected in [Stage 5](../../../README.md). The notebook calls the installed package for calculations and validation. Keep one kernel active throughout the interactive run.

| Section | Action | Evidence |
|---|---|---|
| 00 | Read settings and validate the input inventory. | File sizes and checksums match. The eligibility summary identifies the analysis populations. |
| 01 | Calculate district and zone rates, seasonality and spatial association. | Review support, neighbours and signed departures. |
| 02 | Estimate annual zonal trends. | Examine slopes, adjusted tests and detection simulations. |
| 03 | Compare products and fit the conditional model. | Inspect outcome counts and estimates for the VIIRS-positive population. |
| 04-01 | Generate three external scan directories. | Check the case, coordinate and parameter files, plus both Poisson population files. |
| 04-02 | Integrate native results after all three models finish. | Require `RESULTS_VALIDATED` for both primary models and validated restricted results. |
| 90 | Generate the main and supplementary outputs. | Review the registries, figure data and any deferred products. |
| 99 | Record run metadata and close the analysis. | Use the matching `_close` directory for the presentation exporter. |

If `canonical_input_identity=DIFFERENT` appears, stop and inspect the handoff. The validator compares every staged file with `data/input_sha256.json` before checking the scientific inputs.

## External processing

Pause after 04-01. The notebook prepares the files and checks the results. Run the [three SaTScan models](../../../docs/satscan.md) externally, keeping every native output in its model’s directory. Resume at 04-02. A missing result or an incomplete family prevents a complete scientific run.

For a recorded execution, see [reproducibility](../../../docs/reproducibility.md). Use [run validation](../../../docs/testing.md) after Section 99.
