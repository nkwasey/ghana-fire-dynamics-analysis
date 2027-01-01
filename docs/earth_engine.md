# Regenerating burned-area observations

The included CSVs support the complete local analysis. Use this guide when you need an independent export from Google Earth Engine. Keep new observations in a separate location and preserve the inputs used for any completed run.

## Prepare the assets

1. Complete Stage 1 using the same study geography as the analysis.
2. Find `out/workflows/<run_id>/gee_upload/`. Upload the national boundary (`gha_admin0`), five reporting zones (`acz`) and 260 districts (`districts_within_acz`) as table assets in your authorised Earth Engine project.
3. In the [viewer](../RP1_Project/rp1_gee_ba_scripts/c3/scripts/01_ghana_viewer_c3.js) and [exporter](../RP1_Project/rp1_gee_ba_scripts/c3/scripts/02_monthly_csv_exporter_c3.js), set `C3.ghanaAsset`, `C3.zoneAsset` and `C3.districtAsset` using the asset mapping. Keep a copy of the exact remote scripts and asset identifiers.
4. Inspect the uploaded units, source availability, projection and grid alignment. The vector preparation uses EPSG:32630. Earth Engine reduces the observations on the native MODIS sinusoidal grid using pixel centres.

## Export the study

For each zone, export the direct zone observations and all of its districts. Leave the district filter empty. Use the complete support periods and retain the supplied schema. The annual files contain 12 monthly records per unit.

| Burnable-area support | Years | District files | Zone files |
|---|---|---:|---:|
| BA2001 | 2001–2024 | 120 | 120 |
| BA2012 | 2012–2024 | 65 | 65 |

Each file should contain 69 fields. Preserve raw CSV precision and identifiers. Keep combined-zone previews and test subsets outside the delivery. Failed or unresolved exports must be investigated before merging.

## Check and admit the delivery

From the repository root, test the local JavaScript source and reference examples.

```bash
python RP1_Project/rp1_gee_ba_scripts/c3/tests/run_offline.py
```

For Stage 2, supply the directory of your 370 verified CSVs using `--ba-input-dir` and a descriptive label for the actual remote geography using `--boundary-label`. Keep the validation report, input checksums and remote processing record together. The offline tests cannot confirm remote asset identity or product accuracy.

For the burn-date and land-cover rules see [burned-area methods](../RP1_Project/docs/burned_area_methods.md) and the [CSV field definitions](../RP1_Project/rp1_gee_ba_scripts/c3/docs/CSV_DICTIONARY.md).
