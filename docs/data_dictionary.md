# Reading the analytical datasets

Each monthly panel has 111 fields. Select the reporting level first. Within a level, `unit_id` and `yyyymm` identify a single record. The time key is a six-digit year and month, such as `201202` for February 2012. Use identifiers for joins and names for display.

## Common variables

| Field | Meaning and unit |
|---|---|
| `parent_code` | Parent agro-climatic zone of a district |
| `modis_ba_km2_ba2001` | Monthly mapped burned area in km² within the BA2001 fixed union |
| `modis_burnable_km2_union_ba2001` | Fixed area eligible for the long-run rate, km² |
| `modis_burned_pixel_count_ba2001` | Monthly mapped burned-pixel count used by the Poisson scans |
| `modis_ba_any_ba2012` | Indicator of mapped burning in the paired analysis |
| `modis_burnable_km2_union_ba2012` | Fixed area eligible for the paired analysis, km² |
| `viirs_det_primary` | Count of primary VIIRS detections |
| `viirs_det_primary_any` | Indicator of at least one primary VIIRS detection |
| `viirs_frp_active_days` | UTC days contributing an eligible fire radiative power measurement |
| `viirs_frp_mean_mw` | Mean of the daily maximum fire radiative power values, MW |

The derived `district_departure` field in S2 is the signed district departure from the parent agro-climatic zone (ACZ). Subtract the direct zone rate from the district rate. Both are measured in km² of annual mapped burning per 100 km² of fixed burnable land.

BA2001 and BA2012 identify the years when the respective eligibility windows begin. A field with the suffix `_annual_ba2001` uses a year-specific denominator. The primary long-run rates use the fixed union. Avoid summing a fixed area over the repeated monthly rows.

## Missing values and evidence

A zero count can mean no qualifying detection during an observed month. A blank value may indicate a month outside sensor coverage or a measurement withheld by a quality check. Examine the support flags and evidence table before aggregating. For example, a positive count with no valid positive mean FRP would fail model validation.

The separate `ba_observation_support.csv` contains the 69 source fields plus family, source path, SHA-256 and row number. Keep it with the panels. The mapped value can be zero under the study’s observation rule even when the product cannot establish complete absence of fire.

Use the [full field register](../RP1_Project/rp1_analysis/docs/Data_Schema_Contract.md), [analytical roles](../RP1_Project/rp1_analysis/docs/Data_Contract.md) and [burned-area fields](../RP1_Project/rp1_gee_ba_scripts/c3/docs/CSV_DICTIONARY.md) for exact definitions.
