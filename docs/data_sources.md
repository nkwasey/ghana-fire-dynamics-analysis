# Data sources and access

The software combines boundary files, annual exports of monthly burned-area measurements and satellite active-fire detections. Preserve the original input files and their checksums alongside the acquisition dates.

## Included inputs

- **Study boundaries.** The [geographic input inventory](../geo_data_prep/docs/data_sources.md) lists the layers in `geo_data_prep/data/raw/`, their fields and coordinate systems. The FIRMS archive has its own screening geography. See [attribution and reuse](#attribution-and-reuse) for sources, adaptations and licence terms.
- **Mapped burned area.** Monthly observations come from the Moderate Resolution Imaging Spectroradiometer (MODIS) MCD64A1 Collection 6.1 (Giglio et al., 2021). The burned-area algorithm uses a native sinusoidal grid. The [Earth Engine collection](https://developers.google.com/earth-engine/datasets/catalog/MODIS_061_MCD64A1) describes the burn date and quality bands.
- **Land cover.** Annual MCD12Q1 Collection 6.1 data (Friedl & Sulla-Menashe, 2022) define the areas eligible for analysis. Consult the [land-cover collection](https://developers.google.com/earth-engine/datasets/catalog/MODIS_061_MCD12Q1) for the classification bands.

The 370 annual CSVs under `RP1_Project/rp1_gee_ba_scripts/downloads/c3_release/` include the study measurements and their supporting evidence. The repository does not contain the global raster collections. See [Earth Engine](earth_engine.md) to obtain new exports.

## Acquired observations

The [NASA Fire Information for Resource Management System (FIRMS)](https://firms.modaps.eosdis.nasa.gov/download/) provides standard-processing MODIS detections and observations from the Visible Infrared Imaging Radiometer Suite (VIIRS) on Suomi NPP. The study uses `MODIS_SP` and `VIIRS_SNPP_SP`. It excludes near-real-time records and other VIIRS platforms. Follow the [FIRMS guide](firms.md) to retrieve these data.

Record the product, acquisition interval, source version, retrieval time and file hashes. A repeat download can yield different records. Use the [reference-data route](reproducibility.md) when the exact snapshot is available. Before sharing data, review provider terms and permissions separately from the software licence.

## Attribution and reuse

The project author has confirmed permission to redistribute the supplied data. The [BSD 3-Clause licence](../LICENSE) covers the software. When sharing original or adapted data, retain the relevant credits and licence links, describe any changes and avoid implying endorsement by the providers.

### Administrative boundaries

The national boundary and 260 districts come from Ghana Statistical Services, [Ghana – Subnational Administrative Boundaries](https://data.humdata.org/en/dataset/cod-ab-gha), COD-AB version 01, distributed through OCHA West and Central Africa and the Humanitarian Data Exchange (HDX). The records have a validity date of 8 March 2021. The source licence is [CC BY 3.0 IGO](https://creativecommons.org/licenses/by/3.0/igo/).

### Climatic map and reporting boundaries

The study author aligned the right-hand map in [Figure 5 of Yamba et al. (2023)](https://doi.org/10.1371/journal.pclm.0000023.g005) with the national outline in ArcGIS Pro and digitised the five agro-climatic zones. The original map is © 2023 Yamba et al., licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

The study projected the district and climatic boundaries to UTM zone 30N (EPSG:32630), assigned each whole district to the zone with the largest overlap and combined the districts by zone. The resulting reporting boundaries can differ from the digitised climatic boundaries. Credit both sources and describe any further changes. See [analytical geography](geography.md) for the assignment checks.

### Other geographic inputs

The seven-class `Agro_ecological_zone` layer is a separate, optional example. The study uses the five-zone climatic layer. The supplied records do not identify the original provider or licence of the seven-class example.

The FIRMS archive includes a national screening boundary and geographic references for checking assignments. Preserve the [geography manifest](../RP1_Project/rp1_firms_archive/data/reference/geography/geography-manifest.json) and its original identifiers.

### Satellite data

The 370 annual CSV files contain monthly measurements derived in Google Earth Engine from MCD64A1 and MCD12Q1. Cite both products using the references below. The BA2001 and BA2012 series cover overlapping years. Select the appropriate series using `ba_domain` to avoid double counting. Acknowledge NASA FIRMS separately for the active-fire records obtained for the analysis.

## References

Friedl, M., & Sulla-Menashe, D. (2022). *MODIS/Terra+Aqua land cover type yearly L3 global 500m SIN grid V061* [Data set]. NASA Land Processes Distributed Active Archive Center. [https://doi.org/10.5067/MODIS/MCD12Q1.061](https://doi.org/10.5067/MODIS/MCD12Q1.061)

Giglio, L., Justice, C., Boschetti, L., & Roy, D. (2021). *MODIS/Terra+Aqua burned area monthly L3 global 500m SIN grid V061* [Data set]. NASA Land Processes Distributed Active Archive Center. [https://doi.org/10.5067/MODIS/MCD64A1.061](https://doi.org/10.5067/MODIS/MCD64A1.061)

Yamba, E. I., Aryee, J. N. A., Quansah, E., Davies, P., Wemegah, C. S., Osei, M. A., Ahiataku, M. A., & Amekudzi, L. K. (2023). Revisiting the agro-climatic zones of Ghana: A re-classification in conformity with climate change and variability. *PLOS Climate, 2*(1), e0000023. [https://doi.org/10.1371/journal.pclm.0000023](https://doi.org/10.1371/journal.pclm.0000023)
