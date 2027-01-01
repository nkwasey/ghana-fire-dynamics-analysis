# Fire radiative power

Fire radiative power (FRP), measured in megawatts (MW), describes the rate of radiant energy release associated with an active-fire observation. The study summarises daily maxima to describe observed activity during months with eligible detections.

## From detections to a monthly mean

1. For the Visible Infrared Imaging Radiometer Suite (VIIRS), select nominal and high confidence for the FRP stream before removing duplicates independently of the count stream. For the Moderate Resolution Imaging Spectroradiometer (MODIS), first use the count stream’s representatives, then select nominal and high confidence.
2. For each district and each agro-climatic zone, group eligible observations by day in Coordinated Universal Time (UTC). Keep the largest FRP on that day.
3. Add the daily maxima in the month and divide by the number of days with eligible observations. With no eligible day the monthly mean remains missing.

For example, two observations of 0 and 12 MW on one day give a daily maximum of 12 MW. A maximum of 8 MW on another day makes the two-day mean 10 MW. Extra observations on the first day do not give that day more weight. Compute the zonal maximum directly from all eligible observations in the zone.

## Zero readings

A zero FRP can accompany a valid detection. The VIIRS guide describes conditions including M13 saturation in which the retrieval can be set to zero (Schroeder et al., 2024, section 3.1.3). An individual zero cannot establish the cause or imply an absence of burning. Keep the reported value, confidence, date and source identity.

A zero accompanied by a positive measurement does not determine the daily maximum. Review days with an all-zero maximum. A missing or non-positive value cannot enter the logarithmic model. Do not impute a value to permit the transformation.

## Inspect the diagnostics

Stage 3 writes the following files to `RP1_Project/rp1_mv_firms_panels/out/runs/<run_id>/qa/`.

| File | Interpretation |
|---|---|
| `viirs_zero_frp_observations.csv` | Which records reported zero, their sources, locations and confidence classes |
| `viirs_zero_frp_daily_summary.csv` | Whether other observations on an affected unit-day had positive values |
| `viirs_frp_integrity_summary.json` | Annual source hashes, counts, warnings and agreement with monthly aggregation |

The observation file has one row per zero-valued observation identifier (`obs_id`). Check `count_stream`, `frp_stream`, `eligible_frp` and `disposition` alongside the time, source file, coordinates, confidence class and assigned units. A single observation can belong to both a district and a zone.

The daily file has one row per affected `level`, `unit_id` and `date_utc`. Compare `zero_observations`, `positive_observations` and `maximum_frp_mw`. A true `all_eligible_values_zero` flag warrants review. If there are no relevant records, the corresponding CSV contains only column headings.

At Stage 3, `AWAITING_BURNABLE_SUPPORT` means that the merged denominator is still needed to check the model population. The analysis requires positive burnable area as well as a positive VIIRS count. The replay below checks this population without changing the Stage 3 records.

## Replay against the analysis panel

After Stage 4, use the same run identifier at the repository root. This command writes a new set of diagnostics outside the source run and compares the measurements with the district panel. The paired check considers positive burnable area and the VIIRS-positive model population from February 2012.

```bash
python -m mv_firms_panels.stages.frp_integrity \
  --run-dir "RP1_Project/rp1_mv_firms_panels/out/runs/$RUN_ID" \
  --output-dir "$HOME/frp_review_$RUN_ID" \
  --analysis-panel RP1_Project/rp1_analysis/data/raw/fire_panel_district_monthly_consolidated_2001_2024.csv \
  --paired-start 201202
```

Choose an unused destination. Review all warnings and reconcile discrepancies against the source records before fitting the model.

## Reference

Schroeder, W., Giglio, L., & Hall, J. (2024). [*Collection 2 Visible Infrared Imaging Radiometer Suite (VIIRS) 375-m active fire product user’s guide*](https://www.earthdata.nasa.gov/s3fs-public/2024-07/VIIRS_C2_AF-375m_User_Guide_1.0.pdf) (Version 1.0). NASA Earthdata.
