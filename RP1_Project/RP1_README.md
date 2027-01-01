# Ghana Fire Dynamics processing components

Use the [repository instructions](../README.md) from the repository root to install and run the project. The editable source installation includes the analysis package `rp1-analysis-v1==1.0.0`. Reserve a separate environment for [non-editable distribution checks](../docs/testing.md).

| Component | Purpose |
|---|---|
| [Geography](../geo_data_prep/README.md) | Prepare district and reporting boundaries. |
| [Earth Engine](../docs/earth_engine.md) | Produce or validate annual burned-area observations. |
| [FIRMS archive](rp1_firms_archive/README.md) | Acquire and check standard-processing active-fire records. |
| [Monthly panels](rp1_mv_firms_panels/MV-FIRMS_README.md) | Assign observations and summarise them by unit and month. |
| [Panel merge](docs/merge_profiles.md) | Combine the two observation streams and preserve evidence. |
| [Analysis](rp1_analysis/README.md) | Run the notebook and produce the tables and figures. |

The common [workflow configuration](../configs/workflow.json) specifies the observation windows and input locations. Keep the same configuration and run identifier from geography through analytical input preparation. Use the [data dictionary](../docs/data_dictionary.md) to distinguish source coverage, missing observations and measured zeros.
