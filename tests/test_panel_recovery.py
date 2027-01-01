"""Exercise panel restart using real CLI stages and isolated annual SP ZIPs."""
from pathlib import Path
import shutil
import subprocess
import sys

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import box
import yaml

from c3_fixture import write_delivery
from test_archive_sp_zip_direct import intake
from test_firms_area_workflow import area_project, forbidden, save
from test_workflow_configuration import ROOT, workflow
import firms_archive_workflow as archive


def test_firms_recovery_matches_uninterrupted_science(tmp_path, monkeypatch):
    cfg, producer, _ = area_project(tmp_path)
    policy = producer["acquisition"]
    panel = tmp_path / archive.FIRMS
    monkeypatch.setattr(workflow, "ROOT", tmp_path)
    monkeypatch.setattr(workflow, "FIRMS", panel)
    # The panel subprocess must use the checkout under test.
    for name in ("src", "configs/schemas"):
        shutil.copytree(ROOT / archive.FIRMS / name, panel / name)
    cfg["geo_config"] = "geo.yaml"
    save(tmp_path / "geo.yaml", {"project_root": ".", "inputs": {"national": {"path": cfg["land_mask"]}}})
    save(tmp_path / "workflow.json", cfg)
    template = yaml.safe_load((ROOT / archive.FIRMS / "configs/ghana_full.yaml").read_text(encoding="utf-8"))
    template["outputs"]["prepare_year_qa_exports"]["enabled"] = False
    _, source = write_delivery(tmp_path / "fixture")
    universe = pd.read_csv(source)
    metadata = panel / "data/metadata/unit_universe.csv"
    shutil.copyfile(source, metadata)
    staged = [metadata]
    for level in template["io"]["inputs"]["polygons"]:
        rows = universe[universe.level == level["level"]]
        fields = {level["unit_id_field"]: rows.unit_id, level["unit_name_field"]: rows.unit_name}
        level["path"] = f"data/{level['level']}.geojson"
        polygons = [box(i - 1.5, 7.5, i - 0.5, 8.5) for i in range(len(rows))]
        file = panel / level["path"]
        gpd.GeoDataFrame(fields, geometry=polygons, crs=4326).to_file(file, driver="GeoJSON")
        staged.append(file)
    (tmp_path / cfg["firms_config"]).write_text(yaml.safe_dump(template), encoding="utf-8")
    manifest = tmp_path / "RP1_Project/geo_handoff_manifest.json"
    save(manifest, {"files": {str(f.relative_to(tmp_path)): {"sha256": workflow.sha(f)} for f in staged}})

    monkeypatch.setattr(archive, "intake_module", lambda _: intake)
    api = archive.archive_api(ROOT)
    monkeypatch.setattr(archive, "archive_api", lambda _: api)
    monkeypatch.setattr(api.core.requests, "get", forbidden)
    monkeypatch.setattr(api.core, "map_key", lambda _: "fixture-local-only")

    def synthetic(url, config):
        if "/api/data_availability/" in url:
            return (b"data_id,min_date,max_date\nMODIS_SP,2000-11-01,2024-12-31\n"
                    b"VIIRS_SNPP_SP,2012-01-20,2024-12-31\n"), {}
        assert "/api/area/csv/" in url
        source, _, _, start = url.split("/")[-4:]
        modis = source == "MODIS_SP"
        channels = "brightness,bright_t31" if modis else "bright_ti4,bright_ti5"
        text = (f"latitude,longitude,{channels},scan,track,acq_date,acq_time,"
                "satellite,instrument,confidence,version,frp,daynight,type\n")
        if start == "2024-01-01":
            identity = "Aqua,MODIS,80,61.03" if modis else "N,VIIRS,n,2"
            text += f"8.1,-1,330,300,1,1,{start},0230,{identity},4,N,0\n"
        return text.encode("utf-8"), {}

    monkeypatch.setattr(api.core, "get_bytes", synthetic)
    delivery = archive.prepare_archive_step(tmp_path, tmp_path / "producer", cfg, "delivery")
    annual = Path(delivery["origin_archive_manifest"]).parent / "annual"
    acceptance = tmp_path / delivery["acceptance_path"]
    # Stage one validated ZIP delivery under independent panel IDs. The synthetic
    # reporting units deliberately replace the full district geography.
    study = cfg["study"]
    monkeypatch.setattr(archive, "verify_admission",
                        lambda root, state, *args: archive.read(state / "archive_admission.json"))
    launch = workflow.run
    write = archive.write_new
    results = []
    for run_id in ("control", "request", "partial"):
        state = tmp_path / cfg["output_root"] / run_id
        out = archive.panel_output(tmp_path, cfg, run_id)
        bundle = out / "source_inputs"
        intake.stage_archive(annual, bundle, study, acceptance)
        save(state / "geo.json", {"project_manifest_sha256": workflow.sha(manifest)})
        save(state / "archive_admission.json", {"bundle_root": bundle.relative_to(tmp_path).as_posix(),
                                                 "acquisition_policy": policy})
        monkeypatch.setattr(sys, "argv", ["workflow", "--config", "workflow.json", "--run-id", run_id, "firms"])
        request = state / "firms_request.json"
        receipt = state / "firms.json"
        generated = panel / f"configs/generated/{run_id}.yaml"

        def interrupt_after_request(path, value):
            write(path, value)
            if path == request:
                raise InterruptedError("request saved")

        def interrupt_after_preparation(command, cwd):
            assert "--skip-existing" not in command
            launch([*command[:command.index("pipeline")], "prepare-year", "--sensor", "viirs", "--year", "2024"], cwd)
            raise InterruptedError("annual preparation complete")

        def run_pipeline(command, cwd):
            assert ("--skip-existing" in command) == (run_id != "control")
            launch([*command, "--no-plots"], cwd)

        if run_id != "control":
            with monkeypatch.context() as interrupt:
                if run_id == "request":
                    interrupt.setattr(archive, "write_new", interrupt_after_request)
                else:
                    interrupt.setattr(workflow, "run", interrupt_after_preparation)
                with pytest.raises(InterruptedError):
                    workflow.main()
            assert request.is_file() and not receipt.exists()
            assert generated.exists() == (run_id == "partial")
            assert not (state / ".archive_workflow.lock").exists()
        monkeypatch.setattr(workflow, "run", run_pipeline)
        if run_id == "partial":
            sentinel = out / "qa/prepare_year_viirs_2024_manifest.json"
            original = (workflow.sha(sentinel), sentinel.stat().st_mtime_ns)
            data = next((out / "fires_canonical/viirs").glob("*.csv*"))
            clean = data.read_bytes()
            data.write_bytes(clean + b"\n")
            with pytest.raises(subprocess.CalledProcessError):
                workflow.main()
            assert not receipt.exists() and data.read_bytes() != clean
            data.write_bytes(clean)
        workflow.main()
        assert archive.read(receipt)["request_sha256"] == workflow.sha(request)
        if run_id == "partial":
            assert original == (workflow.sha(sentinel), sentinel.stat().st_mtime_ns)
        monthly = pd.read_csv(out / "panel_monthly/panel_monthly_ext.csv")
        assert len(monthly) == 120
        for sensor in ("modis", "viirs"):
            assert monthly[sensor + "_det_nh"].sum() == 2
            assert monthly[sensor + "_frp_mean_mw"].dropna().tolist() == [4.0, 4.0]
        results.append(monthly.drop(columns="run_id").sort_values(["level", "unit_id", "yyyymm"]).reset_index(drop=True))
        with pytest.raises(ValueError, match="already completed"):
            workflow.main()
    for resumed in results[1:]:
        pd.testing.assert_frame_equal(results[0], resumed, check_exact=True)
