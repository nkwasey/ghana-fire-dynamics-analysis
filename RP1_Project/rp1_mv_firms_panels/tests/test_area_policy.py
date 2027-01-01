"""Area SP study policy, ingestion, support and reuse regression tests."""
from copy import deepcopy
from datetime import date
import hashlib
import json
from pathlib import Path

import pandas as pd
import pytest
import yaml

from mv_firms_panels.cli.commands import (
    CliError, _gate_stage_execution, _validate_combine_skip_existing_contract,
)
from mv_firms_panels.core.archive_authority import (
    validate_acquisition_policy, validate_area_evidence,
)
from mv_firms_panels.core.config import AppConfig, load_config
from mv_firms_panels.core.input_profiles import InputProfileError, source_profile_evidence
from mv_firms_panels.stages.aggregate_monthly import AggregateMonthlyError, _validated_month_keys
from mv_firms_panels.stages.combine_panels import (
    CombinePanelsError, _validate_monthly_rows, combine_panels,
)
from test_archive_sp_combine_evidence import _case
from test_archive_sp_input_profile import records, staged


ROOT = Path(__file__).resolve().parents[1]
POLICY = {"method": "area_api", "bbox": [-3.6, 4.4, 1.6, 11.5],
          "batch_days": 5, "allow_country_fallback": False}


def _digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _area():
    source = "VIIRS_SNPP_SP"
    required = {(source, 2024): (date(2024, 2, 24), date(2024, 2, 29))}
    basis = {"source": source, "method": "api_sp", "processing_status": "SP",
             "bbox": list(POLICY["bbox"]), "batch_days": 5}
    scope = {**basis, "year": 2024, "source_sha256": "a" * 64,
             "checked_start": "2024-02-24", "checked_end": "2024-02-29",
             "availability": {"data_id": source, "min_date": "2012-01-20", "max_date": "2024-02-29"}}
    batches = []
    for start, end in ((24, 28), (29, 29)):
        batch = {**basis, "checked_start": f"2024-02-{start}", "checked_end": f"2024-02-{end}"}
        identity = _digest(batch)
        batch.update(batch_id=identity, sha256="b" * 64, rows=0,
                     file=f"api-batches/{identity[:24]}/{'b' * 24}.csv")
        batches.append(batch)
    payload = {"contract": "ghana-firms-acquisition-v1", "scope": scope, "batches": batches}
    acquisition = {"identity_contract": payload["contract"], "coverage": scope, "batches": batches,
                   "source_sha256": scope["source_sha256"], "batch_count": 2,
                   "acquisition_sha256": _digest(payload)}
    part = {"source": source, "year": 2024, "coverage": deepcopy(scope),
            "coverage_start": scope["checked_start"], "coverage_end": scope["checked_end"],
            "source_sha256": scope["source_sha256"], "acquisition": acquisition}
    return {"acquisition_policy": deepcopy(POLICY), "source_coverage": [deepcopy(scope)],
            "partitions": [part]}, required


def _config():
    raw = yaml.safe_load((ROOT / "configs/ghana_full.yaml").read_text(encoding="utf-8"))
    study = {"start_yyyymm": 202402, "end_yyyymm": 202402}
    raw["study"] = {**study, "viirs_support_start_yyyymm": 201201}
    raw["processing"]["time_range"].update(study)
    for sensor, source in raw["io"]["inputs"]["firms_points"].items():
        source["acquisition"] = deepcopy(POLICY)
        for item in ("sensor_time_ranges", "sensor_coverage"):
            raw["processing"][item][sensor].update(study)
        raw["outputs"]["rp1_exports"]["sensors"][sensor]["window"].update(study)
    return raw


@pytest.mark.parametrize("change", [
    {"batch_days": 6}, {"batch_days": True}, {"batch_days": 0}, {"allow_country_fallback": True},
    {"bbox": [0, 1, 0, 2]}, {"bbox": [0, 1, 2, float("nan")]}, {"method": "country_annual"},
    {"unexpected": 1},
])
def test_rejects_ambiguous_or_unsafe_area_settings(change):
    with pytest.raises(ValueError):
        validate_acquisition_policy({**POLICY, **change})


def test_verified_area_allows_exact_coverage_and_zero_record_batches():
    manifest, required = _area()
    validate_area_evidence(manifest, POLICY, required)


@pytest.mark.parametrize("field,value", [
    ("checked_start", "2024-02-28"), ("checked_end", "2024-03-01"),
    ("source", "VIIRS_NOAA20_SP"), ("processing_status", "NRT"), ("method", "annual"),
    ("batch_days", 2), ("bbox", [-3, 4, 1, 11]), ("rows", -1), ("batch_id", "a" * 64),
    ("file", "../data.csv"), ("sha256", "0" * 64),
])
def test_rejects_mismatched_or_tampered_batches(field, value):
    manifest, required = _area()
    manifest["partitions"][0]["acquisition"]["batches"][1][field] = value
    with pytest.raises(ValueError, match="Area|area"):
        validate_area_evidence(manifest, POLICY, required)


def test_rejects_unavailable_dates_and_missing_policy():
    manifest, required = _area()
    manifest["partitions"][0]["acquisition"]["coverage"]["availability"]["max_date"] = "2024-02-28"
    with pytest.raises(ValueError, match="availability"):
        validate_area_evidence(manifest, POLICY, required)
    manifest.pop("acquisition_policy")
    with pytest.raises(ValueError, match="acquisition"):
        validate_area_evidence(manifest, POLICY, required)


def test_area_policy_cannot_be_applied_to_an_unverified_annual_family(tmp_path):
    path, source, _ = staged(tmp_path, records())
    source.acquisition = POLICY
    with pytest.raises(InputProfileError, match="verified"):
        source_profile_evidence(input_config=source, sensor="viirs", year=2024, points_path=path,
                                repo_root=tmp_path)


@pytest.mark.parametrize("field", ["policy", "columns", "low", "land", "threshold", "window", "nulls"])
def test_archive_study_rejects_inconsistent_scientific_controls(field):
    raw = _config()
    AppConfig.model_validate(raw)
    viirs = raw["io"]["inputs"]["firms_points"]["viirs"]
    if field == "policy":
        viirs["acquisition"]["batch_days"] = 2
    elif field == "columns":
        viirs["column_map"]["frp"] = "TYPE"
    elif field == "low":
        raw["processing"]["confidence_model"]["include_low"] = False
    elif field == "land":
        raw["io"]["inputs"]["land_mask"] = None
    elif field == "threshold":
        raw["processing"]["frp_policy"]["min_frp_mw"] = -1
    elif field == "window":
        raw["processing"]["sensor_time_ranges"]["modis"]["start_yyyymm"] = 202401
    else:
        raw["missingness_semantics"]["frp_mean_null_when_no_active_days"] = False
    with pytest.raises(ValueError):
        AppConfig.model_validate(raw)


def test_yaml_duplicate_setting_is_not_silently_overwritten(tmp_path):
    path = tmp_path / "duplicate.yaml"
    path.write_text("processing:\n  sensors_enabled: [viirs]\n  sensors_enabled: [modis]\n")
    with pytest.raises(ValueError, match="Duplicate"):
        load_config(path, validate_paths=False)


@pytest.mark.parametrize("field,value", [
    ("det_low", None), ("det_high", 1.5), ("det_nominal", -1), ("det_nh", 1),
    ("frp_sum_daily_max_mw", "not_a_value"), ("frp_active_days", 30),
    ("frp_mean_mw", float("inf")), ("frp_mean_mw", None), ("frp_mean_mw", 6.0),
])
def test_observed_month_errors_cannot_be_filled_as_absence(field, value):
    universe = pd.DataFrame([{"level": "acz", "unit_id": "001"}])
    # The count representative can be low while an independent NH FRP survives.
    row = {**universe.iloc[0].to_dict(), "yyyymm": 202402, "viirs_det_low": 1,
           "viirs_det_nominal": 0, "viirs_det_high": 0, "viirs_det_nh": 0,
           "viirs_frp_active_days": 1, "viirs_frp_sum_daily_max_mw": 5.0, "viirs_frp_mean_mw": 5.0}
    kwargs = dict(sensor="viirs", universe=universe, archived=True)
    _validate_monthly_rows(pd.DataFrame([row]), **kwargs)
    with pytest.raises(CombinePanelsError):
        _validate_monthly_rows(pd.DataFrame([{**row, f"viirs_{field}": value}]), **kwargs)


def test_invalid_canonical_dates_and_duplicate_months_fail():
    row = {"level": "acz", "unit_id": "001", "yyyymm": 202413}
    with pytest.raises(AggregateMonthlyError):
        _validated_month_keys(pd.DataFrame([row]))
    row["yyyymm"] = 202402
    with pytest.raises(CombinePanelsError, match="duplicate"):
        _validate_monthly_rows(pd.DataFrame([row, row]), sensor="viirs",
                               universe=pd.DataFrame([row]), archived=True)


def test_resume_recomputes_orphans_and_never_skips_unreceipted_outputs(tmp_path):
    target = tmp_path / "annual.csv"
    target.write_text("interrupted")
    args = dict(stage="prepare_year", repo_root=tmp_path, cfg=AppConfig.model_validate(_config()),
                sentinel_path=tmp_path / "receipt.json", output_candidates=[target],
                contracted_schema_checks=[], force=False)
    assert _gate_stage_execution(**args, skip_existing=True)[0]
    with pytest.raises(CliError, match="sentinel"):
        _gate_stage_execution(**args, skip_existing=False)


@pytest.mark.parametrize("role", ["tamper", "omit"])
def test_reuse_requires_both_sensor_traces(tmp_path, role):
    kwargs, _ = _case(tmp_path)
    path = combine_panels(**kwargs).manifest_path
    args = dict(repo_root=tmp_path, manifest_path=path, cfg=kwargs["cfg"])
    _validate_combine_skip_existing_contract(**args)
    receipt = json.loads(path.read_text())
    entries = receipt["active_fire_method"]["source_preparation_evidence"]
    trace = next(item for item in entries if "source_observation_trace_modis" in item["path"])
    if role == "tamper":
        (tmp_path / trace["path"]).write_text("changed")
    else:
        entries.remove(trace)
        path.write_text(json.dumps(receipt))
    with pytest.raises(CliError, match="evidence"):
        _validate_combine_skip_existing_contract(**args)


def test_archive_calendar_requires_all_firms_dates_and_accepts_burned_area_settings():
    cfg = AppConfig.model_validate(_config())
    study = {**cfg.study.model_dump(), "ba2012_support_start_yyyymm": 201201,
             "analysis_overlap_start_yyyymm": 201202}
    assert cfg.study.matches_acceptance(study)
    for key in cfg.study.model_dump():
        assert not cfg.study.matches_acceptance({**study, key: 202312})
        assert not cfg.study.matches_acceptance({k: v for k, v in study.items() if k != key})
