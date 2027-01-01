"""Availability and monthly spacing in the active-fire diagnostics."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest
from mv_firms_panels.core.config import load_config
from mv_firms_panels.stages.visualise import (
    VisualiseError,
    _calendar_series,
    check_visualise_reuse,
    visualise,
)


def _cfg():
    root = Path(__file__).resolve().parents[1]
    return load_config(
        root / "configs/example_project.yaml", validate_paths=False, repo_root=root
    ).config


def _panel() -> pd.DataFrame:
    # Both a missing unit and a real zero contribute to January.
    cells = [
        (201112, "a", None, 1), (201112, "b", None, 0),
        (201201, "a", 0, 3), (201201, "b", None, 0),
        (201202, "a", 3, 0), (201202, "b", 4, 1),
    ]
    return pd.DataFrame.from_records([
        {
            "level": level, "unit_id": f"{level}_{unit}", "year": key // 100,
            "month": key % 100, "yyyymm": key, "modis_det_nh": modis,
            "viirs_det_nh": count, "viirs_frp_active_days": None,
        }
        for level in ("district", "acz")
        for key, unit, count, modis in cells
    ])


def test_structural_missingness_zero_and_positive_months_survive_roundtrip(tmp_path):
    panel = _panel()
    before = panel.copy()
    result = visualise(cfg=_cfg(), repo_root=tmp_path, run_id="availability",
                       panel_monthly_df=panel, make_plots=False)
    pd.testing.assert_frame_equal(panel, before)
    written = pd.read_csv(result.summaries_monthly_path)
    for frame in (result.summaries_monthly, written):
        assert len(frame) == 6
        assert frame["viirs_frp_active_days"].isna().all()
        for level in ("district", "acz"):
            series = frame.loc[frame.level.eq(level)]
            assert pd.isna(series.viirs_det_nh.iloc[0])
            assert series.viirs_det_nh.iloc[1:].tolist() == [0, 7]
            assert series.modis_det_nh.tolist() == [1, 3, 1]
    missing = result.qa_summary["steps"]["monthly_totals"]["missing_by_metric"]
    assert missing == {"viirs_frp_active_days": 6, "viirs_det_nh": 2, "modis_det_nh": 0}


def test_month_grid_spans_year_boundary_without_interpolation():
    panel = pd.DataFrame({"yyyymm": ["201203", "201112", "201201"], "det": [4, 1, 0]})
    plotted = _calendar_series(panel, "yyyymm")
    assert plotted.index.astype(str).tolist() == ["2011-12", "2012-01", "2012-02", "2012-03"]
    assert plotted.det.iloc[:2].tolist() == [1, 0]
    assert pd.isna(plotted.det.iloc[2])
    assert plotted.det.iloc[3] == 4


@pytest.mark.parametrize("keys", [[201213], [201200], [20121], [None], [201211, 201211]])
def test_reject_invalid_or_repeated_period(keys):
    with pytest.raises(VisualiseError):
        _calendar_series(pd.DataFrame({"yyyymm": keys}), "yyyymm")


def test_visualise_reuse_checks_input_policy_and_missing_outputs(tmp_path):
    cfg = _cfg()
    run = tmp_path / cfg.outputs.base_dir / "availability"
    source = run / "panel_monthly/panel_monthly.csv"
    source.parent.mkdir(parents=True)
    _panel().to_csv(source, index=False)
    result = visualise(cfg=cfg, repo_root=tmp_path, run_id="availability", make_plots=False)
    check_visualise_reuse(run, cfg, make_plots=False)
    with pytest.raises(VisualiseError, match="figures"):
        check_visualise_reuse(run, cfg, make_plots=True)
    manifest = json.loads(result.manifest_path.read_text(encoding="utf-8"))
    result.manifest_path.write_text(json.dumps({"panel_sha256": manifest["panel_sha256"]}))
    with pytest.raises(VisualiseError, match="calendar"):
        check_visualise_reuse(run, cfg, make_plots=False)
    result.manifest_path.write_text(json.dumps(manifest))
    _panel().iloc[:-1].to_csv(source, index=False)
    with pytest.raises(VisualiseError, match="panel has changed"):
        check_visualise_reuse(run, cfg, make_plots=False)
