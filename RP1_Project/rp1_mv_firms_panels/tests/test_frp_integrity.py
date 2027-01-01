"""VIIRS diagnostic tests use synthetic observations and real archive-profile fixtures."""

import csv
import json
import sys

import pandas as pd
import pytest

from mv_firms_panels.cli.commands import CliError, _validate_combine_skip_existing_contract
from mv_firms_panels.core.hashing import sha256_file
from mv_firms_panels.stages import frp_integrity as qa
from mv_firms_panels.stages.combine_panels import combine_panels
from test_archive_sp_combine_evidence import _case


def _csv(path):
    with path.open(encoding="utf-8", newline="") as fp:
        return list(csv.DictReader(fp))


def _evidence(root, path):
    return {"path": path.relative_to(root).as_posix(), "sha256": sha256_file(path)}


def _sample(root, *, values=(0, 4), coords=True):
    run = root / "out" / "runs" / "test"
    folder = run / "qa"
    folder.mkdir(parents=True)
    trace = folder / "source_observation_trace_viirs_2024.csv"
    rows = []
    for i, power in enumerate(values):
        for stream in ("count", "frp"):
            for level, unit in (("district", "D"), ("acz", "Z")):
                rows.append(["test", "viirs", 2024, "input.shp", f"id{i}", stream, level, unit,
                             f"viirs|N|2024-01-01|120{i}|5.123456|-1.234567",
                             f"2024-01-01T12:0{i}:00Z", "n", power] +
                            ([5.1234561, -1.2345672] if coords else []))
    with trace.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(qa.TRACE_COLUMNS + (("latitude", "longitude") if coords else ()))
        writer.writerows(rows)
    for name in ("input.shp", "count.csv", "frp.csv"):
        (root / name).write_text(name, encoding="utf-8")
    count = _evidence(root, root / "count.csv")
    frp = _evidence(root, root / "frp.csv")
    part = {"year": 2024, **count, "frp_path": frp["path"], "frp_sha256": frp["sha256"]}
    receipt = dict(sensor="viirs", year=2024, run_id="test", source_file="input.shp",
                   source_file_identity=[_evidence(root, root / "input.shp")],
                   fires_canonical_csv=count, fires_frp_canonical_csv=frp,
                   source_observation_trace_csv={**_evidence(root, trace), "rows": len(rows)})
    summary = folder / "prepare_year_viirs_2024_summary.json"
    summary.write_text(json.dumps(receipt), encoding="utf-8")
    receipt["qa_summary_json"] = _evidence(root, summary)
    (folder / "prepare_year_viirs_2024_manifest.json").write_text(json.dumps(receipt), encoding="utf-8")
    policy = dict(sensor="viirs", run_id="test", effective_time_window={"start_yyyymm": 202401, "end_yyyymm": 202412},
                  steps={"frp": {"min_frp_mw": 0}, "read_fires_canonical": {"partitions": [part]}})
    maximum = max(values, default=0)
    panel = pd.DataFrame([
        dict(run_id="test", level=level, unit_id=unit, yyyymm=202401,
             viirs_det_nh=len(values), viirs_det_low=0, viirs_det_nominal=len(values), viirs_det_high=0,
             viirs_frp_mean_mw=maximum, viirs_frp_p95_daily_max_mw=maximum,
             viirs_frp_active_days=1, viirs_frp_sum_daily_max_mw=maximum)
        for level, unit in (("district", "D"), ("acz", "Z"))
    ])
    return dict(repo_root=root, run_dir=run, policy=policy, panel=panel, panel_sha256="a"*64,
                output_dir=root / "reports")


@pytest.mark.parametrize("coords", [True, False])
def test_trace_identity_and_daily_aggregation(tmp_path, coords):
    args = _sample(tmp_path, coords=coords)
    report = qa.build_integrity(**args)
    assert report["status"] == "PASS"
    assert report["zero_observations"] == report["zero_count_stream"] == report["zero_frp_stream"] == 1
    assert report["reconciled_monthly_means"] == {"acz": 1, "district": 1}
    assert report["affected_days"] == {"acz": 1, "district": 1}
    obs, = _csv(args["output_dir"] / qa.OBS)
    assert obs["latitude"] == ("5.1234561" if coords else "5.123456")
    assert obs["district_id"] == "D" and obs["acz_id"] == "Z"
    assert obs["eligible_frp"] == "True"
    for day in _csv(args["output_dir"] / qa.DAYS):
        assert day["all_eligible_values_zero"] == "False"
        assert day["positive_observations"] == day["zero_observations"] == "1"
        assert float(day["maximum_frp_mw"]) == 4
    hashes = [sha256_file(p) for p in sorted(args["output_dir"].iterdir())]
    qa.build_integrity(**args)
    assert hashes == [sha256_file(p) for p in sorted(args["output_dir"].iterdir())]


@pytest.mark.parametrize("values", [(1,), ()])
def test_no_zero_or_no_observations_preserve_headers(tmp_path, values):
    args = _sample(tmp_path, values=values)
    if not values:
        args["panel"] = args["panel"].iloc[:0]
    report = qa.build_integrity(**args)
    assert report["status"] == "PASS" and report["zero_observations"] == 0
    for file, fields in ((qa.OBS, qa.OBS_COLUMNS), (qa.DAYS, qa.DAY_COLUMNS)):
        assert (args["output_dir"] / file).read_text().splitlines() == [",".join(fields)]


def test_zero_day_warning_preserves_detection_and_zero(tmp_path, caplog):
    args = _sample(tmp_path, values=(0,))
    report = qa.build_integrity(**args)
    assert report["status"] == "WARN" and report["days_with_zero_maximum"] == 2
    assert report["warnings"] and "zero maximum FRP" in caplog.text
    assert all(float(day["maximum_frp_mw"]) == 0 for day in _csv(args["output_dir"] / qa.DAYS))
    assert args["panel"].viirs_det_nh.eq(1).all()


@pytest.mark.parametrize("invalid", [-1, float("inf"), float("nan")])
def test_invalid_power_fails_before_reports(tmp_path, invalid):
    args = _sample(tmp_path, values=(invalid,))
    with pytest.raises(ValueError, match="Invalid VIIRS power"):
        qa.build_integrity(**args)
    assert not args["output_dir"].exists()


@pytest.mark.parametrize("field", ["frp_mean_mw", "frp_active_days", "frp_sum_daily_max_mw",
                                   "frp_p95_daily_max_mw", "det_nh"])
def test_independent_reconciliation_rejects_damaged_panel(tmp_path, field):
    args = _sample(tmp_path)
    args["panel"].loc[1, "viirs_" + field] = 7
    with pytest.raises(ValueError, match="disagree"):
        qa.build_integrity(**args)


@pytest.mark.parametrize("mean", [0, -1, None, float("inf"), 8.5, 4])
def test_model_guard_and_matching(tmp_path, mean):
    args = _sample(tmp_path)
    file = tmp_path / "merged.csv"
    pd.DataFrame([dict(level="district", unit_id="D", yyyymm=202401, viirs_det_primary=2,
                       viirs_frp_mean_mw=mean, modis_burnable_km2_union_ba2012=100)]).to_csv(file, index=False)
    args.update(analysis_panel=file, paired_start=202401)
    if mean == 4:
        assert qa.build_integrity(**args)["model_inputs"]["positive_model_rows"] == 1
    else:
        with pytest.raises(ValueError, match="RQ3"):
            qa.build_integrity(**args)


def test_archive_pipeline_generates_and_verifies_integrity_reports(tmp_path, monkeypatch):
    args, _ = _case(tmp_path)
    run = tmp_path / "out/runs/sp"
    target = run / "qa"
    managed = [target / f for f in (qa.SUMMARY, qa.OBS, qa.DAYS)]
    report = json.loads(managed[0].read_text())
    assert report["status"] == "PASS" and report["zero_count_stream"] == 1 and report["zero_frp_stream"] == 0
    assert _csv(managed[1])[0]["disposition"] == "confidence_excluded"
    assert _csv(managed[2]) == []
    receipt = combine_panels(**args).manifest_path
    manifest = json.loads(receipt.read_text())
    evidence = manifest["active_fire_method"]["source_preparation_evidence"]
    assert all(_evidence(tmp_path, file) in evidence for file in managed)
    dest = tmp_path / "replay"
    monkeypatch.setattr(sys, "argv", ["frp_integrity", "--run-dir", str(run), "--output-dir", str(dest)])
    qa.main()
    assert all(file.read_bytes() == (dest / file.name).read_bytes() for file in managed)
    with pytest.raises(SystemExit):
        qa.main()
    managed[1].write_bytes(managed[1].read_bytes() + b"\n")
    with pytest.raises(ValueError, match="FRP integrity"):
        combine_panels(**args, write_outputs=False)
    with pytest.raises(CliError, match="evidence"):
        _validate_combine_skip_existing_contract(repo_root=tmp_path, manifest_path=receipt, cfg=args["cfg"])


@pytest.mark.parametrize("target", ["input.shp", "count.csv", "frp.csv",
                                    "out/runs/test/qa/source_observation_trace_viirs_2024.csv"])
def test_replay_rejects_changed_inputs(tmp_path, target):
    args = _sample(tmp_path)
    (tmp_path / target).write_bytes(b"changed")
    with pytest.raises(ValueError, match="hash mismatch"):
        qa.build_integrity(**args)
    assert not args["output_dir"].exists()


def test_check_rejects_missing_rq3_district_month(tmp_path):
    args = _sample(tmp_path)
    file = tmp_path / "merged.csv"
    pd.DataFrame([dict(level="district", unit_id="Other", yyyymm=202401, viirs_det_primary=2,
                       viirs_frp_mean_mw=4, modis_burnable_km2_union_ba2012=100)]).to_csv(file, index=False)
    with pytest.raises(ValueError, match="omits observed"):
        qa.build_integrity(**args, analysis_panel=file, paired_start=202401)
