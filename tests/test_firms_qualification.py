"""Offline tests for diagnostic source comparison and AF export integrity."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("qualify_firms", ROOT / "tools/qualify_firms.py")
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


def test_schedule_and_mask_without_credentials(tmp_path):
    env = {k: v for k, v in os.environ.items() if k != "FIRMS_MAP_KEY"}
    result = subprocess.run([sys.executable, "-B", str(ROOT / "tools/qualify_firms.py"), "preview"],
                            env=env, cwd=tmp_path, capture_output=True, text=True, check=True)
    plans = json.loads(result.stdout)
    assert [(plans[k]["families"], plans[k]["batches"]) for k in ("control", "pilot")] == [(37, 2707), (2, 148)]
    for plan in plans.values():
        assert plan["availability_checked"] is False
        assert plan["acquisition_policy"]["allow_country_fallback"] is False


def test_observation_multiplicity_zero_and_raw_digest(tmp_path):
    data = (b"latitude,longitude,acq_date,acq_time,confidence,type,frp\n"
            b"1,2,2024-01-01,7,n,0,0\n1,2,2024-01-01,0007,n,0,7.2\n")
    batch = {"file": "batch.csv", "sha256": hashlib.sha256(data).hexdigest(), "rows": 2}
    path = tmp_path / batch["file"]
    path.write_bytes(data)
    rows = check.measurements(batch, tmp_path)
    case = dict(latitude=1, longitude=2, date="2024-01-01", time="0007", confidence="n")
    found = check.diagnostic_rows(rows, case)
    assert [r["frp_raw"] for r in found] == ["0", "7.2"]
    assert [r["row"] for r in found] == [1, 2]
    path.write_bytes(data.replace(b"7.2", b"7.3"))
    with pytest.raises(ValueError, match="checksum"):
        check.measurements(batch, tmp_path)


def test_probe_comparison_stops_on_source_change(tmp_path):
    data = b"latitude,longitude,acq_date,acq_time,confidence,type,frp,version\n1,2,2024-01-01,9,n,0,8.3,2\n"
    (tmp_path / "raw.csv").write_bytes(data)
    class FakeAPI:
        @staticmethod
        def probe(config, source, start, end):
            return {"batches": [{"file": "raw.csv", "sha256": hashlib.sha256(data).hexdigest(), "rows": 1,
                                 "checked_start": start, "checked_end": end}]}
    case = dict(latitude=1, longitude=2, date="2024-01-01", time="0009", confidence="n",
                area_mw=[0], expected_intervals=1)
    selection = dict(probes=[["VIIRS_SNPP_SP", case["date"], case["date"]]], diagnostics=[case])
    with pytest.raises(ValueError, match="review"):
        check.probes(FakeAPI, {"downloads": tmp_path}, selection, tmp_path)
    result = check.read(tmp_path / "probe_report.json")
    assert result["status"] == "SOURCE_REVIEW_REQUIRED"
    assert result["observations"][0]["measurements"][0]["frp_mw"] == 8.3
    assert (tmp_path / "raw.csv").read_bytes() == data


def test_annual_export_checks_even_when_both_views_are_changed(tmp_path):
    study = dict(start_yyyymm=202401, end_yyyymm=202412, viirs_support_start_yyyymm=201201)
    def verify():
        return check.verify_exports(tmp_path, study, {"acz": 1, "district": 1}, "test")
    for sensor in ("viirs", "modis"):
        for level in ("district", "acz"):
            root = tmp_path / level / sensor
            root.mkdir(parents=True)
            for kind in ("base", "ext"):
                fields = check.read(ROOT / "RP1_Project/rp1_mv_firms_panels/configs/schemas" /
                                    f"rp1_af_monthly_{kind}_{sensor}.schema.json")["required"]
                d = pd.DataFrame(0, index=range(12), columns=fields)
                d["run_id"], d["level"], d["unit_id"], d["schema_version"] = "test", level, "one", "rp1_af_monthly_v1"
                d["unit_code" if level == "acz" else "parent_code"] = "CZ"
                d["month"], d["year"], d["yyyymm"] = range(1, 13), 2024, range(202401, 202413)
                d[sensor + "_pct_high_conf"] = float("nan")
                d[sensor + "_frp_mean_mw"] = d[sensor + "_frp_p95_daily_max_mw"] = None
                if kind == "ext":
                    d[sensor + "_in_coverage_flag"] = True
                    d[sensor + "_structural_missing_flag"] = False
                token = "ext_" if kind == "ext" else ""
                d.to_csv(root / f"rp1_af_{level}_{token}acz_code_CZ.csv", index=False)
    assert len(verify()["files"]) == 8
    for path in (tmp_path / "acz/viirs").glob("*.csv"):
        d = pd.read_csv(path)
        d.loc[0, "viirs_pct_high_conf"] = 0.0
        d.to_csv(path, index=False)
    with pytest.raises(ValueError, match="High-confidence"):
        verify()
    for path in (tmp_path / "acz/viirs").glob("*.csv"):
        d = pd.read_csv(path)
        d.loc[0, "viirs_pct_high_conf"] = float("nan")
        d.loc[1, "viirs_frp_active_days"] = 30
        d.loc[1, ["viirs_frp_mean_mw", "viirs_frp_p95_daily_max_mw"]] = 0
        d.to_csv(path, index=False)
    with pytest.raises(ValueError, match="support"):
        verify()
