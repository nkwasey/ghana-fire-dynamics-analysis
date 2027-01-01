# Ghana Fire Dynamics Analysis

## 1. Introduction

This repository provides the code and study inputs for analysing landscape fires in Ghana from January 2001 to December 2024. It combines monthly mapped burned area with active-fire detections from satellite observations across 260 districts and five agro-climatic zones (ACZs).

The analysis asks where and when burning occurs, how annual burned-area rates change, and how often the two satellite products record fire activity in the same district and month. Space-time scans identify concentrations of activity and measure how often districts appear in significant clusters.

Explore the maps and district results in the [Ghana Fire Observatory](https://nkwasey.com/research/ghana-fires/observatory/index.html).

Follow the five stages below to generate the analytical datasets, run the notebook, and produce the research tables and figures. Use the presentation exporter to create a separate set of illustrations for talks. These observational measures describe satellite records. Multiple detections may represent a single fire.

## 2. Environment setup

### 2.1 System requirements

Use Bash on Linux or Windows Subsystem for Linux (WSL 2). Start with Git, Conda, and a `python` command that runs Python 3.13 for the initial file checks. The Conda environment supplies Python 3.13, Node.js 24, JupyterLab and the scientific packages.

Install [SaTScan](https://www.satscan.org/download_satscan_for_linux.html) 10.3.3 separately for Stage 5. WSL users can open the generated parameter files in the desktop application on Windows. The standard acquisition route requires an internet connection and a free [NASA FIRMS access key](https://firms.modaps.eosdis.nasa.gov/api/map_key/) for Stage 3. The included burned-area data allow you to work without a Google Earth Engine account.

### 2.2 Download the repository

Choose a short, writable path with space for the environment, sensor downloads, intermediate datasets and outputs. Use **one** of these two routes. Verify the source before creating settings or installing the packages.

**Git checkout.** When the selected release is available on GitHub, start in the parent directory. For replication, confirm the selected commit against the study record.

```bash
git clone https://github.com/nkwasey/ghana-fire-dynamics-analysis.git
cd ghana-fire-dynamics-analysis
git rev-parse HEAD
python -I -B tools/package_clean_source.py audit --checkout .
```

**Packaged source.** If you received the project release ZIP, check its SHA-256 against the accompanying checksum, extract it once and run the following commands from the parent directory. Use the packaged release for this route because it includes a required empty directory. A Git checkout creates this directory during processing.

```bash
cd ghana-fire-dynamics-analysis
python -I -B tools/package_clean_source.py audit --staged .
```

Proceed only when the chosen audit reports `PASS`. Run the rest of the commands in order, starting at the repository root. If any command fails, stop and resolve the cause before continuing.

### 2.3 Create the computational environment

```bash
df -h .
python -I -B tools/check_workspace.py &&
conda env create -n ghana-fire-dynamics -f environment.yml &&
conda activate ghana-fire-dynamics
```

The workspace check should report `WORKSPACE_COMPATIBILITY=PASS`. If file permissions fail on a mounted drive, see [workspace recovery](docs/troubleshooting.md). Use a fresh environment dedicated to this checkout.

### 2.4 Install the project

```bash
python -I -B tools/install_local.py &&
python -m pip check
```

The local installer registers four editable packages from the source tree. Check for `PROJECT_INSTALLATION=PASS` and no dependency conflicts.

### 2.5 Verify the installation

```bash
python tools/qualify_source_checkout.py --origins-only &&
python tools/preflight_environment.py --timeout-seconds 90 --kernel-timeout-seconds 90 &&
python -B -m pytest -q -p no:cacheprovider geo_data_prep/tests/test_reporting.py
```

Check that all imports resolve to this checkout, the preflight reports `RP1_ENVIRONMENT_PREFLIGHT=PASS` and the reporting tests pass. The preflight starts and shuts down a temporary notebook kernel. [Environment details](docs/environment.md) cover installation checks and separate non-editable distribution tests.

## 3. Study design and data requirements

### 3.1 Spatial and temporal coverage

| Study component | Coverage |
|---|---|
| Reporting geography | 260 whole districts in five ACZs |
| Monthly panels | January 2001 to December 2024, 288 months |
| Burned-area support | Fixed burnable land over 2001–2024 (BA2001) and 2012–2024 (BA2012) |
| VIIRS source record | Starts on 20 January 2012 |
| Paired observations | February 2012 to December 2024, 155 complete months |

The Moderate Resolution Imaging Spectroradiometer (MODIS) provides the mapped burned-area product and an active-fire record. The Visible Infrared Imaging Radiometer Suite (VIIRS) on Suomi NPP provides the paired active-fire detections.

The long-run rates use the BA2001 burnable area. The comparison with VIIRS uses BA2012. Holding each denominator fixed makes annual rates comparable over its study period.

### 3.2 Input datasets

| Input | How to obtain it | Use |
|---|---|---|
| National, district and zone boundaries | Included under `geo_data_prep/data/raw/` | National screening, district assignment and mapping |
| MODIS MCD64A1 burned area and land-cover evidence | 370 annual files included in the repository | Monthly mapped area, burned pixels and burnable land |
| MODIS and Suomi NPP VIIRS active-fire observations | NASA Fire Information for Resource Management System (FIRMS), Stage 3 | Detection counts, activity and fire radiative power (FRP) |

**Reproducing an exact dataset.** The instructions below make a fresh FIRMS acquisition. Source records can change between downloads. If you have a verified study archive or analytical input package, select the [reference-data route](docs/reproducibility.md) before running Stage 1.

### 3.3 Analysis configuration

Keep the settings in [workflow.json](configs/workflow.json) unchanged to replicate the study. Choose a fresh run identifier once and use it throughout the workflow. Retain this Bash session for the processing commands.

```bash
export RUN_ID=ghana_fire_dynamics
```

The workflow stores the run record in `out/workflows/<run_id>/`. The notebook uses the same identifier to name its output directories. Use a fresh checkout for an independent repeat so the analysis inputs remain separate.

### 3.4 Workflow overview

```mermaid
flowchart TD
    A[Prepare geography] --> B[Validate burned-area exports]
    A --> C[Acquire and process active fires]
    B --> D[Merge monthly panels]
    C --> D
    D --> E[Run the notebook through 04-01]
    E --> F[Run three SaTScan models]
    F --> G[Resume at 04-02 and generate study outputs]
    G --> H[Export presentation figures]
```

## 4. Stage 1 — Prepare the analytical geography

The workflow assigns each district to the zone with the largest overlapping area. It retains whole districts and dissolves them into reporting zones. It uses projected coordinates in metres (EPSG:32630).

```bash
geo-prep validate --config geo_data_prep/configs/example_acz.yaml &&
python tools/run_workflow.py --config configs/workflow.json --run-id "$RUN_ID" geo
```

Review the district and zone maps. Inspect `geo_data_prep/out/<run_id>/qa/reporting_verification.json` and `qa/reference_coverage.csv` in the same run. The expected district counts are 58 in the Coastal Zone, 110 in the Forest Zone, 45 in the Guinea Savannah, 20 in the Sudan Savannah and 27 in the Transition Zone.

The [geography guide](docs/geography.md) explains small gaps in reference coverage and the boundary checks. Stage 1 also prepares three Earth Engine upload bundles. Continue with the supplied exports in Stage 2 unless you are regenerating the remote observations.

## 5. Stage 2 — Prepare the burned-area observations

Each supplied CSV covers one year, one zone, one reporting level and one period of burnable-area support. Validate the exports and record exactly which files enter the analysis.

```bash
python tools/run_workflow.py --config configs/workflow.json --run-id "$RUN_ID" \
  --profile c3 --ba-input-dir RP1_Project/rp1_gee_ba_scripts/downloads/c3_release \
  --boundary-label approved_boundary_release consolidate-ba
```

Use `approved_boundary_release` only with the corresponding bundled geography and exports. Check `out/workflows/<run_id>/ba/c3/validation_report.json` and `source_lock.json`. The complete delivery contains 370 files with 69 fields and 117,660 records across both reporting levels and support periods.

See [Earth Engine exports](docs/earth_engine.md) to generate an independent delivery.

## 6. Stage 3 — Acquire and process active-fire observations

### 6.1 Configure NASA FIRMS access

Use the following hidden prompt in Bash. Keep your key outside the repository. The key is required only for acquisition.

```bash
read -r -s -p "NASA FIRMS MAP_KEY: " FIRMS_MAP_KEY
printf '\n'
export FIRMS_MAP_KEY
```

See [NASA FIRMS key setup](docs/firms.md) for a local check that confirms the configured key without displaying it.

### 6.2 Download and validate the observations

The `rp1_firms_archive` component prepares a request plan, downloads standard-processing observations in short intervals and checks each annual file. The area request surrounds Ghana. The national boundary determines which observations enter the archive.

```bash
python tools/run_workflow.py --config configs/workflow.json --run-id "$RUN_ID" archive-plan
```

Review the requested sources, dates and geographic extent before starting the download.

```bash
python tools/run_workflow.py --config configs/workflow.json --run-id "$RUN_ID" archive
```

After successful acquisition, remove the key from this shell and stage the verified files.

```bash
unset FIRMS_MAP_KEY
python tools/run_workflow.py --config configs/workflow.json --run-id "$RUN_ID" archive-admit
```

Check that the archive provides 24 MODIS years and 13 Suomi NPP VIIRS years. The first VIIRS year has partial source coverage.

### 6.3 Generate the monthly active-fire panels

```bash
python tools/run_workflow.py --config configs/workflow.json --run-id "$RUN_ID" firms
```

The `rp1_mv_firms_panels` component assigns observations to the Stage 1 geography. The primary counts use nominal and high confidence. For FRP, the workflow averages daily maxima over days with eligible detections.

Review `RP1_Project/rp1_mv_firms_panels/out/runs/<run_id>/qa/`. Check the confidence, duplicate and spatial assignment summaries, then inspect `viirs_frp_integrity_summary.json`. A source-reported zero FRP can accompany a valid detection. The [FRP guide](docs/frp_method.md) explains how to interpret these records. Review the [monthly totals and figures](docs/firms.md#read-the-monthly-totals-and-figures) for missing months and partial coverage.

## 7. Stage 4 — Assemble the monthly datasets

Merge observations using the reporting unit and month as keys.

```bash
python tools/run_workflow.py --config configs/workflow.json --run-id "$RUN_ID" --profile c3 merge
```

Inspect the outputs in `out/workflows/<run_id>/merge/c3/`.

| Dataset | Rows | Fields |
|---|---:|---:|
| District monthly panel | 74,880 | 111 |
| ACZ monthly panel | 1,440 | 111 |
| `ba_observation_support.csv` | 117,660 | 73 |

Keep the support file with the panels. It distinguishes usable observations, withheld values and the evidence underlying a reported zero. A missing value should never be silently converted to zero.

Prepare the panels, support records, boundaries and input inventory for analysis.

```bash
python tools/run_workflow.py --config configs/workflow.json --run-id "$RUN_ID" --profile c3 analysis-inputs
```

## 8. Stage 5 — Run the analysis notebook

### 8.1 Validate inputs and choose how to run the notebook

Change to the analysis directory. Run the remaining commands from this directory.

```bash
cd RP1_Project/rp1_analysis
python scripts/validate_inputs.py &&
python scripts/render_data_schema_contract.py --check &&
python scripts/render_data_contract_roles.py --check
```

Require `RP1_ANALYSIS_V1_INPUT_VALIDATION=PASS`, `CANONICAL_INPUT_IDENTITY=MATCH` and both schema checks to pass. Resolve any mismatch before opening the notebook.

Register the notebook kernel once in the active environment.

```bash
python -m ipykernel install --sys-prefix --name ghana-fire-dynamics \
  --display-name "Python (Ghana Fire Dynamics)"
```

Choose one route before starting the analysis. For a saved copy of the executed notebook and a record of each SaTScan invocation, follow [Record a complete execution](docs/reproducibility.md#record-a-complete-execution). After that route passes validation, go directly to Section 9.

For an interactive run with the SaTScan desktop application, continue below. The study validates the native results. A manual invocation has no automatic record of which executable produced those files.

```bash
export RP1_NOTEBOOK_RUN_ID="$RUN_ID"
jupyter lab --no-browser
```

Open the local address printed by JupyterLab in your browser. Keep the access token private. Open `ghana_fire_dynamics_analysis.ipynb` and select **Python (Ghana Fire Dynamics)**. Confirm the displayed run identifier before proceeding.

### 8.2 Run the scientific analyses

Run the cells in order through the code cell in **04-01**.

| Notebook section | What it does |
|---|---|
| 00 | Checks configuration, input identity and the eligible populations |
| 01 · RQ1 | Calculates long-run rates, signed departures from zone rates, seasonality and spatial association |
| 02 · RQ2 | Estimates annual trends and evaluates uncertainty and detectability |
| 03 · RQ3 | Compares the two products and models the absence of mapped burned area in VIIRS-positive months |
| 04-01 | Prepares the three space-time scan designs and displays their file locations |

### 8.3 Execute the three SaTScan models

> [!IMPORTANT]
> Pause before **04-02**. Keep the notebook and kernel running while you execute all three models. Do not run the entire notebook unattended.

In SaTScan, open each parameter file shown by 04-01. Each model has its own folder under `out/runs/<run_id>_sec/04_secondary_concentration/satscan/`.

| Parameter file | Model | Expected districts |
|---|---|---:|
| `MCD64A1_POISSON_PRIMARY.prm` | Mapped burned pixels, discrete Poisson | 250 |
| `VIIRS_STP_PRIMARY.prm` | Active-fire detections, space-time permutation | 249 |
| `MCD64A1_POISSON_GT50.prm` | Burned pixels in districts with more than 50 km² of fixed burnable land | 231 |

For each model, check that the case and coordinate files belong to its own folder. The Poisson models also use a population file for exposure. Run the supplied settings and retain the native files in the model’s `results/` directory. Keep each main report, cluster file (`.col.txt`), membership file (`.gis.txt`) and simulation maxima (`.llr.txt`). Wait for all three runs to finish. See [SaTScan execution](docs/satscan.md) for batch commands and file checks.

### 8.4 Integrate the results and finish the notebook

Resume the same kernel at **04-02**. Check for `RESULTS_VALIDATED` for the primary scans and successful integration of the restricted scan. Resolve any incomplete result before continuing.

Run Sections **90 and 99** to create the tables, figures and reproducibility records. After the final cell completes, save the notebook before restarting the kernel or clearing outputs. To retain cell outputs, save an executed copy outside the repository. In JupyterLab, choose **File → Shut Down** and confirm. If you stop the server in the terminal, press Ctrl+C once and answer the shutdown prompt. Return to the same Bash session in the analysis directory.

```bash
python scripts/validate_run.py --run-id "$RUN_ID"
```

Require `RP1_ANALYSIS_V1_RUN_VALIDATION=PASS`. Check that all 32 tables are available, including S21–S24, and all nine generated publication figures have been recorded.

## 9. Generate presentation figures

Use the validated run to export all 26 illustrations in PNG and PDF. Choose an unused output directory for every export.

```bash
python scripts/export_presentation_figures.py \
  --run-dir "out/runs/${RUN_ID}_close" --output-dir "out/presentation_${RUN_ID}" --all
```

Review the export report and inventory for 52 image files. The groups contain two study illustrations, nine RQ1 figures, seven RQ2 figures, four RQ3 figures and four concentration figures. See [presentation figures](docs/presentation_figures.md) for group and individual exports.

## 10. Expected outputs

Paths below are relative to `RP1_Project/rp1_analysis/`.

| Location | Contents |
|---|---|
| `data/raw/` and `data/geo/` | Verified monthly data, supporting evidence and geography |
| `out/runs/<run_id>_sec/` | Model inputs, native results, membership records and sensitivity analysis |
| `out/runs/<run_id>_pub/` | Three main tables (T1–T3), 25 supplementary tables (S1–S25) and four quality assurance (QA) tables |
| `out/runs/<run_id>_pub/` | Five main figures (F2–F6), four supplementary figures (FS1–FS4), figure data and manifests |
| `out/runs/<run_id>_close/` | Execution status, software and input identities, checksums and validation records |
| `out/presentation_<run_id>/` | Presentation images, export report, manifest and inventory |

Figure 1 is the externally prepared study-area map. It is separate from the nine generated publication figures. Publication tables and figure data are CSV files. Generated figures use PNG and PDF. For individual file locations, consult the table and figure registries under `90_integrated/` in the publication directory.

## 11. Additional documentation

| Guide | When to use it |
|---|---|
| [Study design](docs/study_design.md) | Compare the populations and observation windows. |
| [Data sources](docs/data_sources.md) | Check data sources, attribution, reuse and access conditions. |
| [Environment](docs/environment.md) | Check software versions, package locations and disk space. |
| [Geography](docs/geography.md) | Interpret boundary comparisons and coverage warnings. |
| [Earth Engine](docs/earth_engine.md) | Produce new burned-area exports. |
| [FIRMS](docs/firms.md) | Configure access, understand screening and reuse a verified archive. |
| [FRP method](docs/frp_method.md) | Interpret daily maxima, monthly means and diagnostics. |
| [Data dictionary](docs/data_dictionary.md) | Look up fields, units and missing values. |
| [Statistical methods](docs/statistical_methods.md) | Interpret the estimates and their assumptions. |
| [SaTScan](docs/satscan.md) | Prepare, execute and reconcile the three models. |
| [Outputs](docs/outputs.md) | Find a specific table, figure or underlying dataset. |
| [Presentation figures](docs/presentation_figures.md) | Select individual figures and output formats. |
| [Reproducibility](docs/reproducibility.md) | Identify the source snapshot and retain execution evidence. |
| [Troubleshooting](docs/troubleshooting.md) | Recover from interrupted or unsuccessful runs. |
| [Testing](docs/testing.md) | Run the software tests and inspect release evidence. |

## 12. Data availability and attribution

The repository includes the study boundaries, reference geography and 370 annual CSV files of monthly MODIS measurements. Obtain the active-fire detections separately from [NASA FIRMS](docs/firms.md) or use a [verified archive](docs/reproducibility.md) for the original observation period. A new download may differ from the study snapshot. Retain the source credits, retrieval dates and checksums.

## 13. Citation

Sey, N. E. N. (2027). *Ghana Fire Dynamics Analysis* (Version 1.0.0) [Computer software]. GitHub. https://github.com/nkwasey/ghana-fire-dynamics-analysis/releases/tag/v1.0.0

The [software citation record](CITATION.cff) identifies [Nana Ekow Nkwa Sey](https://orcid.org/0000-0001-8143-3825) as the author of version `1.0.0`.

Identify the exact release or commit used and cite the [source datasets](docs/data_sources.md#references) separately. Record retrieval dates for the active-fire observations.

## 14. Licence

The software is distributed under the [BSD 3-Clause licence](LICENSE). The study inputs have separate [data sources, credits and reuse terms](docs/data_sources.md#attribution-and-reuse).
