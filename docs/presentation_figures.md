# Presentation figures

The presentation exporter uses a completed run to create illustrations with titles for talks. It reads existing scientific results. Exporting images does not rerun the analysis.

From `RP1_Project/rp1_analysis`, use the run identifier set in the [README](../README.md). Confirm that `python scripts/validate_run.py --run-id "$RUN_ID"` passes. List the available identifiers before choosing a selection.

```bash
python scripts/export_presentation_figures.py --list
```

| Group | Subject | Figures |
|---|---|---:|
| `study` | Study geography and design | 2 |
| `rq1` | Spatial patterns, seasonality and sensitivity | 9 |
| `rq2` | Trends and uncertainty | 7 |
| `rq3` | Product comparisons | 4 |
| `rq4` | Space-time concentration | 4 |

## Choose a selection

Use one selection per invocation and an unused destination. To export one coastal trend figure in PNG format, run the following command.

```bash
python scripts/export_presentation_figures.py \
  --run-dir "out/runs/${RUN_ID}_close" --output-dir out/talk_coastal \
  --figure rq2_coastal_trend --format png
```

To export all product comparisons in the configured formats, select their group.

```bash
python scripts/export_presentation_figures.py \
  --run-dir "out/runs/${RUN_ID}_close" --output-dir out/talk_comparisons --group rq3
```

To export the complete collection, including the validated scan results, select all figures.

```bash
python scripts/export_presentation_figures.py \
  --run-dir "out/runs/${RUN_ID}_close" --output-dir "out/presentation_${RUN_ID}" --all
```

Expect 26 PNG files and 26 PDFs. Review the export report, inventory and manifest in the destination. Check titles, legends, measurement units and map keys at the intended display size. Keep the records with the artwork so that each illustration can be traced to its run.

## Read the trend and correspondence figures

Each individual trend figure shows the Sen slope, permutation p-value and adjusted q-value above the annual series. The comparison on the right applies the Benjamini–Hochberg threshold to the adjusted q-value. A negative slope alone does not establish a decline.

In the four-state correspondence figure, each bar shows percentages within one agro-climatic zone. The state key below the bars is a required annotation. It identifies the four colour and pattern combinations and gives their counts across Ghana. The counts sum to the total number of paired district-months shown above the key.

For rendering options and provenance, see the [export specification](../RP1_Project/rp1_analysis/docs/Presentation_Figure_Exporter.md).
