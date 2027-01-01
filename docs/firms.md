# Active-fire observations from NASA FIRMS

Use the NASA Fire Information for Resource Management System (FIRMS) to retrieve standard-processing detections from the [MODIS and VIIRS instruments](data_sources.md). The workflow keeps the raw measurements, acquisition records and checksums so that each annual dataset can be traced to its source.

## Configure access

Request a [FIRMS MAP_KEY](https://firms.modaps.eosdis.nasa.gov/api/map_key/). From the repository root, activate the project environment and verify package origins before entering your key.

```bash
conda activate ghana-fire-dynamics
python tools/qualify_source_checkout.py --origins-only
read -r -s -p "NASA FIRMS MAP_KEY: " FIRMS_MAP_KEY
printf '\n'
export FIRMS_MAP_KEY
```

Alternatively, keep a one-line UTF-8 key file outside the repository. Set `key_file` in the selected local producer configuration to the absolute path. A non-blank environment value takes precedence. Clear it with `unset FIRMS_MAP_KEY` before using file-based access.

For the supplied acquisition configuration, this local check prints the key status without transmitting a request or displaying the key.

```bash
python -c "import json; from ghana_fire_archive.core import load_config, map_key; workflow=json.load(open('configs/workflow.json', encoding='utf-8')); key=map_key(load_config(workflow['firms_archive']['producer_config'])); print('FIRMS key is configured' if key else 'FIRMS key is missing'); raise SystemExit(0 if key else 1)"
```

A local format check cannot verify access to NASA. If package imports point elsewhere, follow [troubleshooting](troubleshooting.md) before continuing.

## Acquisition and processing

Run the four Stage 3 commands in the [README](../README.md) with the same configuration and workflow ID.

| Command step | What to inspect |
|---|---|
| `archive-plan` | The offline preview in `out/workflows/<run_id>/archive_plan.json`, including sources, dates and area |
| `archive` | Raw batch receipts, annual data and coverage checks |
| `archive-admit` | Verified annual bundles and the links to their source records |
| `firms` | Filtered observations, geographic assignment, monthly summaries and [FRP checks](frp_method.md) |

The [producer settings](../RP1_Project/rp1_firms_archive/configs/rp1.yaml) use a rectangle from 3.6° W to 1.6° E and 4.4° N to 11.5° N. Requests cover at most five days. The area route has no automatic fallback to a country file. Keep the annual files together with the original batches and receipts.

The national polygon screens the observations. The panel processor selects vegetation detections (type 0), checks duplicates and assigns the points to reporting units. The primary count includes nominal and high confidence. Several detections can represent the same event. The archive covers 24 MODIS and 13 VIIRS sensor-years.

## Read the monthly totals and figures

In `RP1_Project/rp1_mv_firms_panels/out/runs/<run_id>/`, open `summaries/panel_monthly_totals_by_level.csv.gz`. The district and agro-climatic zone rows summarise the same detections. Read each level separately to avoid counting observations twice.

A blank total means that all contributions for the sensor and measure are missing. A zero is a recorded value. In the study archive, VIIRS coverage starts on 20 January 2012. Earlier VIIRS months are blank and January 2012 covers only part of the month. The two `figures/timeseries_*` plots use one interval per calendar month and leave gaps where observations are unavailable.

Check `qa/visualise_summary.json` for the number of missing totals per measure and `qa/visualise_manifest.json` for the panel and output checksums. When reusing a run, the visualisation step checks that the panel and requested outputs still match these records. See [geographic assignment](geography.md) for the comparison between archive labels and analysis units.

## Reuse a verified archive

Start from a fresh, audited checkout. Before Stage 1, make a local copy of the example configuration.

```bash
cp -n configs/workflow_archive_existing.example.json configs/workflow_local.json
```

Set `firms_archive.manifest` in the copy to the absolute Linux path of the verified `archive-manifest.json`. Point directly to the regular JSON file and avoid symbolic links. Keep all its source files, metadata and annual bundles in their original locations. Use `--config configs/workflow_local.json` in **every** workflow command from `geo` through `analysis-inputs`. Run the same four Stage 3 commands. Skip key setup and the key-status check. Existing archives are checked against the configured study and geography before use.
