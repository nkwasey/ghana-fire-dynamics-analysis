# Analytical geography

Stage 1 assigns each whole district to one agro-climatic zone (ACZ). Keeping complete districts makes it possible to compare observations at administrative and zonal scales.

## Assignment

The workflow projects the district and reference-zone polygons to UTM zone 30N (EPSG:32630). For each district, it intersects the district with each reference zone and calculates each area as a share of district area. The largest overlap determines the parent zone. A tie or a district with no eligible overlap requires review under the [geography settings](../geo_data_prep/configs/example_acz.yaml).

The reporting zones are unions of their assigned district polygons. Along a reference boundary, a reporting zone can therefore differ from the original climatic layer. The geographic reference assignments do not split or reallocate observations within a district.

| Reporting zone | Code | Districts |
|---|---|---:|
| Coastal Zone | CZ | 58 |
| Forest Zone | FZ | 110 |
| Guinea Savannah | GS | 45 |
| Sudan Savannah | SS | 20 |
| Transition Zone | TZ | 27 |

## Interpreting the checks

Under `geo_data_prep/out/<run_id>/`, inspect the district crosswalk, maps, `qa/reference_coverage.csv` and `qa/reporting_verification.json`.

- A gap in the independent reference coverage may coexist with an unambiguous district assignment. Check its size and the winning overlap. Investigate a change in district identity, parent zone or the extent of the reporting union.
- District geometries must match the approved sequence. Dissolving districts can change a polygon’s starting vertex, direction or internal order. The `normalised_exact` check aligns temporary copies of a zone and requires exactly matching coordinates, equivalent topology and zero area difference.
- Confirm that the five reporting zones contain all 260 districts, that districts have no positive-area overlap and that each zone equals its assigned district union.

The workflow transfers the projected boundaries and crosswalk to the analysis components. The three [Earth Engine](earth_engine.md) bundles are for a new remote export. A local geometry check cannot establish how a remotely uploaded polygon intersects the raster grid.

## Fire detections close to a boundary

The identifier `ghana-active-fire-nrt-ingest` in the [archive geography manifest](../RP1_Project/rp1_firms_archive/data/reference/geography/geography-manifest.json) refers to the monitoring workflow that supplied the geographic files. This study uses standard-processing MODIS and Suomi NPP VIIRS detections from NASA FIRMS.

The FIRMS archive records each detection’s district from its geographic boundary file and takes the zone from that district. Its geography manifest records the number of decimal places used for the boundary coordinates. The Ghana archive stores six decimal places in degrees. A point near an edge can fall on different sides of the two representations of that edge.

The **analytical panels** use the full-precision reporting polygons prepared in Stage 1. The workflow transforms those layers from EPSG:32630 to the point coordinate system for the spatial join. It keeps the resulting district and ACZ assignments for all calculations. The archive labels remain available for comparison.

When combining the active-fire panels, the workflow checks the source observation ID, acquisition time, point key and fire radiative power against each annual observation trace. The two reports are in `RP1_Project/rp1_mv_firms_panels/out/runs/<run_id>/qa/`.

- `archive_panel_geography_summary.json` gives totals by sensor and year. It covers all prepared annual partitions, including any months outside an analysis window. A detection retained in both the count and VIIRS fire radiative power streams contributes once to the observation total.
- `archive_panel_geography.csv` lists only exceptions, one row per sensor, year and observation ID. It records both sets of labels, the source coordinates, boundary precision and the distance to each assigned reporting boundary in metres. A blank archive precision means that the producer supplied no precision metadata. The panel uses the coordinates at their stored precision, labelled `native`.

A `REVIEW` status flags a different label, a missing archive label or an assignment missing at one reporting level. Check the affected rows against the source and reporting boundaries. Distances are computed in EPSG:32630 and describe proximity to a polygon edge. They do not estimate satellite positioning accuracy. The check never reallocates observations. Invalid observation links stop the combination step.
