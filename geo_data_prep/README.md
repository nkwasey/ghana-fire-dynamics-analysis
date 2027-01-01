# geo_data_prep

Geography preparation for the Ghana RP1 workflow. This subproject assigns whole administrative districts to reference zones by maximum overlap and constructs district-based reporting-zone boundaries. It supplies the geography, identities, crosswalk and metadata needed by downstream processing.

The project includes the source layers and approved analytical shapefiles. A run creates its own directory under `out/`.

## Required inputs

The climatic configuration uses the following shapefile bundles:

| Input | Path relative to `geo_data_prep/` | Role |
|---|---|---|
| Districts | `data/raw/districts/gha_admin2.shp` | Whole administrative units |
| Reference zones | `data/raw/zones/Agro_climatic_zone.shp` | Maximum-overlap assignment |
| Approved district and reporting-zone boundaries | `data/raw/reporting/districts_within_acz.shp` and `data/raw/reporting/acz.shp` | Exact EPSG:32630 shapefiles for the climatic configuration |
| National reference | `data/raw/aoi/gha_admin0.shp` | Validation reference, not a clipping mask |

The distributed ZIP includes these inputs and the additional agro-ecological reference example. Each required bundle has `.shp`, `.shx`, `.dbf`, `.prj` and `.cpg` components. `data/inputs_manifest.json` records their delivered identities. A clean checkout of a larger RP1 repository may follow different data-distribution rules; check that repository's external-data contract and stage all required components before running.

The national and district boundaries come from [Ghana Statistical Services via HDX](https://data.humdata.org/en/dataset/cod-ab-gha) ([CC BY 3.0 IGO](https://creativecommons.org/licenses/by/3.0/igo/)). The five-zone climatic reference was adapted from the right-hand map in [Yamba et al. (2023), Figure 5](https://doi.org/10.1371/journal.pclm.0000023.g005) ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). See [inputs and permissions](docs/data_sources.md#attribution-and-reuse) for the full credits, adaptations and limitations.

## Environment and installation

Use the dedicated `ghana-fire-dynamics` Conda environment for the analysis. Start in the repository root.

```bash
conda activate ghana-fire-dynamics
python --version
python -I -B tools/install_local.py
python -c "import geo_data_prep; print(geo_data_prep.__file__)"
```

The package supports Python 3.12 and 3.13. The shared environment must already provide its declared dependencies, `pytest`, and the build tools required for an editable install. Install or reconcile missing dependencies using the parent project's environment policy; `--no-deps` does not install them. For standalone geography development only, the following assumes the geography directory and its own prepared environment.


```bash
python -m pip install --no-build-isolation --no-deps -e .
```

`requirements-tested.txt` records a tested dependency set; it is not a complete cross-platform lockfile and should not be applied to a shared environment without reviewing the impact on other RP1 packages.

## Quick start

From the `geo_data_prep` directory, with `ghana-fire-dynamics` active:

```bash
python -m pytest
geo-prep validate --config configs/example_acz.yaml
geo-prep run --config configs/example_acz.yaml --run-id example_acz
```

Validation reads the inputs and calculates assignments without creating an analytical output run. The run command writes `out/example_acz/`. Choose a new portable run ID for another run; completed runs are not overwritten. `WARN` can accompany successful structural processing: inspect `qa/qa_summary.json` and the coverage evidence before adopting results.

## Method

For each district, calculate the area intersecting each reference zone divided by the whole district area, in the configured working CRS. Select the largest positive overlap subject to the configured tie rule, write the pairing CSV, and use that serialized pairing to group whole districts. Dissolve the exported whole districts to create the final reporting zones.

Districts are not clipped, snapped, simplified, buffered or silently repaired. A reference overlap below one can occur when a district crosses a zone boundary; it is distinct from full containment of the district within its constructed reporting zone. Reporting zones approximate the reference zones at district scale and are not independent proof of climatic boundary accuracy.

## Main outputs

All paths below are relative to `out/<run_id>/`.

| Path | Contents |
|---|---|
| `unit_universe.csv` | Canonical district and zone identities, parent relationships and projected areas |
| `boundaries/` | Whole-district and reporting-zone bundles in the source district CRS |
| `analysis_boundaries/` | Configured projected district and reporting-zone bundles for analysis |
| `crosswalks/` | Serialized district-zone assignments, reference-overlap crosswalk and provenance |
| `qa/` | Reference overlaps and coverage, constructed hierarchy and QA summary |
| `contract/` | Machine-readable geography contract |
| `inputs_fingerprint.json`, `environment.json`, `outputs_manifest.json` | Input identities, runtime and output hashes |
| `splits/`, `district_lists/`, `plots/` | Optional per-zone layers, lists and numbered district maps |

The climatic configuration requests an EPSG:32630 analysis handoff. The pipeline independently projects whole districts, saves them and dissolves each district group into a reporting zone. It retains the source-CRS boundaries separately. GeoJSON and maps use EPSG:4326.

### Approved analytical boundaries

Only `configs/example_acz.yaml` enables `reporting.enabled`. Its `directory` selects two approved shapefile bundles, and `sha256` identifies all ten files. Each run checks these files against the independently derived districts and reporting zones. Feature order, fields, district and zone identifiers, parent assignments and CRS must agree. District vertices must agree in their original order. For dissolved zones, a different starting vertex, winding, hole order or polygon part order is acceptable only if the geometries are topologically equal, their symmetric difference has zero area and their normalised copies agree exactly in structure and coordinates. This test never changes the delivered geometry. The largest permitted vertex displacement is `1e-6` metres. The absolute tolerance for `ovl_share` is `1e-10`. Configurations may set tighter limits.

After these checks, the pipeline copies the approved components byte for byte into `analysis_boundaries/` and verifies exact district unions. It derives the companion CSV and GeoJSON files from those published shapes. `qa/reporting_verification.json` records the hashes, tolerances and observed differences. A failed check prevents publication. The workflow verifies the pins again when reusing a handoff.

Configurations without the `reporting` section generate their own projected handoff if `crs.analysis` is set.

## Downstream interface

Use files from one completed run together; do not mix boundaries, crosswalks, unit metadata or provenance from different runs.

| Item within `out/example_acz/` | RP1 destination or consumer |
|---|---|
| `unit_universe.csv` | `RP1_Project/rp1_mv_firms_panels/data/metadata/unit_universe.csv`; also read by the merger's configured geography input |
| `analysis_boundaries/acz.*` and `analysis_boundaries/districts_within_acz.*` | Identical EPSG:32630 bundles in `RP1_Project/rp1_mv_firms_panels/data/raw/boundaries/` and `RP1_Project/rp1_analysis/data/geo/` |
| `crosswalks/district_to_acz_max_overlap.csv` and its matching `.provenance.json` | `RP1_Project/rp1_analysis/data/reference/` |
| QA and manifests | Retain with the selected run as supporting evidence |

Copy complete shapefile bundles, including `.cpg`, through the checked geography handoff. The workflow packages the configured national source as a projected GEE upload bundle. FIRMS uses the verified national source shapefile for both fresh and reused geography. The merger's panel outputs and their provenance must be staged into the analysis project's configured input location. A geometry handoff does not establish that independently supplied FIRMS or burned-area exports used compatible boundaries, grid or QA rules. See [integration.md](docs/integration.md).

## Configuration and contract

The configuration sections are `project_root`, optional `reporting`, `inputs`, `crs`, `assignment`, `qa`, `outputs` and `expected`. Paths are resolved against `project_root`, which is resolved relative to the configuration file. Unknown or duplicate settings and invalid value types are rejected. Multilayer inputs require an explicit layer selection when ambiguous.

The canonical unit key is `(level, unit_id)`; district parents use `(parent_level, parent_id)`. Zone and district IDs, names and codes must match the consuming configuration. Reference overlap and constructed coverage are separate concepts. Structural success and `handoff_eligible` do not approve a source for every scientific use. Invalid inputs or failed construction checks prevent publication of a completed run.

## Validation and documentation

```bash
python -m geo_data_prep --help
geo-prep --help
python -m pytest
geo-prep validate --config configs/example_acz.yaml
```

See [configuration.md](docs/configuration.md), [method.md](docs/method.md), [data_dictionary.md](docs/data_dictionary.md), [plots.md](docs/plots.md), [testing.md](docs/testing.md) and [integration.md](docs/integration.md). Input positional accuracy, source permissions, raster-grid reconciliation and downstream analysis require separate review.
