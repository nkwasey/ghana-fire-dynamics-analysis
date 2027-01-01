# Study design

The study follows Ghana’s landscape fire activity over time. Each record describes one calendar month in one district or one agro-climatic zone (ACZ). A mapped burned pixel and a thermal detection provide different evidence about burning. The comparison asks how often those records agree at the same spatial and temporal scale.

## Questions and populations

| Question | Observations | Interpretation |
|---|---|---|
| How do mapped rates and seasonal timing vary? | Districts and ACZs, January 2001 to December 2024 | Compare area mapped per 100 km² of fixed burnable land and when burning is concentrated. |
| Do annual zonal rates change? | 24 annual rates per ACZ | Estimate the direction and size of change and assess the evidence across five tests. |
| When do VIIRS and MCD64A1 agree? | Paired district-months, February 2012 to December 2024 | Describe all four presence states, then model the absence of mapped burned area among VIIRS-positive months. |
| Where and when is activity concentrated? | Burned pixels in the long-run window and active-fire detections in the paired window | Count membership in significant space-time clusters and assess sensitivity to small areas of burnable land. |

The panels cover 260 districts and five zones. Keep districts with complete usable observations and positive fixed burnable area for the corresponding analysis. In the study snapshot, 250 districts qualify for the long-run analysis and 249 for the paired analysis. S1 documents eligibility. The first VIIRS source month is incomplete, so the monthly comparison starts in February 2012. Comparisons requiring whole overlapping calendar years begin in 2013.

## Fixed reference areas

A fixed burnable area is the union of pixels meeting the land-cover rule in at least one year of the specified period. BA2001 uses 2001–2024. BA2012 uses 2012–2024. The two definitions can affect both the mapped area and its denominator. They share observations and cannot be treated as independent samples.

Changing the requested export years leaves the definition of each union unchanged. A different study period requires its own complete source coverage, denominators, configuration and assessment of comparability.

The design is observational. Differences may reflect spatial aggregation, product sensitivity or observation conditions. The analysis does not identify causal drivers or uniquely count fire incidents.

See the [study configuration](../configs/workflow.json), [analysis settings](../RP1_Project/rp1_analysis/config/analysis_contract.yml) and [statistical methods](statistical_methods.md).

## Observation windows in the configuration

The `study` section of `configs/workflow.json` uses six-digit calendar months. The source coverage begins in January 2012 for VIIRS. The complete paired months begin in February.

```json
{
  "study": {
    "start_yyyymm": 200101,
    "end_yyyymm": 202412,
    "viirs_support_start_yyyymm": 201201,
    "ba2012_support_start_yyyymm": 201201,
    "analysis_overlap_start_yyyymm": 201202
  }
}
```
