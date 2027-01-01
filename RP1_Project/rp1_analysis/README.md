# Ghana Fire Dynamics Analysis v1.0.0

This package analyses the monthly fire panels, prepares the space-time scans and generates the publication and presentation outputs. See the [study workflow](../../README.md) for the complete Linux and WSL instructions.

## Normal analysis use

Start in the repository root and follow the environment and input stages. The editable source installation connects `rp1_analysis` to the local `geo_data_prep`, `rp1_firms_archive` and `rp1_mv_firms_panels` components. To check the active analysis package from this directory, run the following command.

```bash
python -c "import rp1_analysis_v1; print(rp1_analysis_v1.__file__)"
```

The path should point inside this checkout. If you are developing only this package in an environment with all dependencies installed, `python -m pip install -e .` registers the current source.

After validating the input inventory, follow the [notebook instructions](docs/Notebook_Cell_Contract.md) for `ghana_fire_dynamics_analysis.ipynb`. Pause after 04-01 and run [all three SaTScan models](../../docs/satscan.md) before continuing. Complete 04-02, 90 and 99, then check the [output inventory](../../docs/outputs.md).

## Scientific interpretation

RQ1 studies spatial and seasonal variation in mapped rates. RQ2 estimates Sen’s slope by zone and uses a studentized Romano–Tirlea permutation procedure. RQ3 estimates the odds of mapped absence among VIIRS-positive district-months using Firth-type penalised GEE. Active-fire days and MODIS active-fire co-detection are not model predictors. The secondary analysis uses discrete Poisson and space-time permutation scans. See [statistical methods](../../docs/statistical_methods.md) and the [analysis configuration](config/analysis_contract.yml).

## Complete source qualification

From the root, run `python tools/qualify_source_checkout.py`. Keep non-editable distribution tests separate from the normal editable environment. The [testing guide](../../docs/testing.md) includes the wheel build, run validation and interpretation of incomplete runs. The [reproducibility guide](../../docs/reproducibility.md) explains how to retain engine receipts and notebook evidence.
