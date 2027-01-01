# Inputs and permissions

The `data/raw` directory contains the supplied project datasets, copied without editing their included component bytes:

| Role | Dataset | CRS | Source fields used |
|---|---|---|---|
| Administrative districts | `districts/gha_admin2.shp` | EPSG:4326 | `adm2_name`; `adm2_pcode` is available if explicitly selected |
| National reference | `aoi/gha_admin0.shp` | EPSG:4326 | Geometry |
| Agro-climatic reference | `zones/Agro_climatic_zone.shp` | EPSG:32630 | `acz_name`; codes configured explicitly |
| Approved reporting districts | `reporting/districts_within_acz.shp` | EPSG:32630 | District keys, names, codes, zone assignments, overlap and coverage |
| Approved reporting zones | `reporting/acz.shp` | EPSG:32630 | Zone keys, names, codes and exact district unions |
| Agro-ecological reference | `zones/Agro_ecological_zone.shp` | EPSG:32630 | `CAPTION` |

Each bundle includes `.shp`, `.shx`, `.dbf`, `.prj` and `.cpg`. Optional spatial-index and descriptive XML files are not required by this workflow. The input inventory records hashes of the exact delivered components. Existing ancillary attributes are not used to substitute for recomputed geometry areas or maximum-overlap assignments.

## Attribution and reuse

The project author has confirmed permission to redistribute these inputs. The [BSD 3-Clause licence](../LICENSE) applies to the software. Preserve the data credits and licence links when redistributing the geographic layers.

The national boundary and 260 districts come from Ghana Statistical Services, [Ghana – Subnational Administrative Boundaries](https://data.humdata.org/en/dataset/cod-ab-gha), COD-AB version 01, distributed through OCHA West and Central Africa and the Humanitarian Data Exchange (HDX). The records have a validity date of 8 March 2021. The source licence is [CC BY 3.0 IGO](https://creativecommons.org/licenses/by/3.0/igo/).

The study author aligned the right-hand map in [Figure 5 of Yamba et al. (2023)](https://doi.org/10.1371/journal.pclm.0000023.g005) with the national outline in ArcGIS Pro and digitised the five agro-climatic zones. The original map is © 2023 Yamba et al., licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

The study projected the district and climatic boundaries to UTM zone 30N (EPSG:32630), assigned each whole district to the zone with the largest overlap and combined the districts by zone. The resulting reporting boundaries can differ from the digitised climatic boundaries. Credit both sources and describe any further changes.

The seven-class `Agro_ecological_zone` layer is a separate, optional example. The study uses the five-zone climatic layer. The supplied records do not identify the original provider or licence of the seven-class example.

The file hashes identify the supplied components. They do not establish positional accuracy on the ground.

## Reference

Yamba, E. I., Aryee, J. N. A., Quansah, E., Davies, P., Wemegah, C. S., Osei, M. A., Ahiataku, M. A., & Amekudzi, L. K. (2023). Revisiting the agro-climatic zones of Ghana: A re-classification in conformity with climate change and variability. *PLOS Climate, 2*(1), e0000023. [https://doi.org/10.1371/journal.pclm.0000023](https://doi.org/10.1371/journal.pclm.0000023)

## Input integrity

Keep input components immutable during processing. For a different source or geographic vintage, use a separate configuration and output run and retain its input hashes. Do not overwrite input files to reproduce a different result under an unchanged identity.
