"""Run the local Area SP workflow with synthetic, fully isolated provider responses."""
from pathlib import Path
import json
import shutil
import sys

import geopandas as gpd
import pytest
import yaml

from mv_firms_panels.core.config import FirmsSensorInput
from mv_firms_panels.core.input_profiles import adapt_archive_sp

from test_firms_archive_workflow import ROOT, intake, project, save, workflow


def area_project(tmp_path):
    project(tmp_path)
    cfg = workflow.read(ROOT / "configs/workflow_firms_area_2024.json")
    producer = workflow.ARCHIVE
    ref = producer / "data/reference/geography"
    shutil.copytree(ROOT / ref, tmp_path / ref)
    preset = tmp_path / cfg["firms_archive"]["producer_config"]
    raw = yaml.safe_load((ROOT / cfg["firms_archive"]["producer_config"]).read_text(encoding="utf-8"))
    raw.update(output_root="../custom", downloads="../test_cache")
    preset.write_text(yaml.safe_dump(raw), encoding="utf-8")
    land = tmp_path / cfg["land_mask"]
    land.parent.mkdir(parents=True)
    for ext in (".shp", ".shx", ".dbf", ".prj", ".cpg"):
        shutil.copyfile((ROOT / cfg["land_mask"]).with_suffix(ext), land.with_suffix(ext))
    cfg.pop("geo_config")
    cfg["firms_config"] = (workflow.FIRMS / "configs/template.yaml").as_posix()
    (tmp_path / cfg["firms_config"]).write_text("outputs: {base_dir: out/test}\n", encoding="utf-8")
    universe = tmp_path / workflow.FIRMS / "data/metadata/unit_universe.csv"
    universe.parent.mkdir(parents=True)
    units = workflow.read(tmp_path / ref / "units.json")
    universe.write_text("level,unit_id,parent_id\n" + "".join(
        f"district,{row['district_id']},{row['zone_id']}\n" for row in units["districts"]), encoding="utf-8")
    return cfg, raw, preset


def forbidden(*args, **kwargs):
    pytest.fail("No external network request or country fallback is allowed")


def test_area_two_products_recovery_reuse_and_lineage(tmp_path, monkeypatch):
    cfg, raw, preset = area_project(tmp_path)
    state = tmp_path / "state"
    api = workflow.archive_api(ROOT)
    monkeypatch.setattr(workflow, "archive_api", lambda _: api)
    monkeypatch.setattr(workflow, "intake_module", lambda _: intake)
    monkeypatch.setattr(api.core.requests, "get", forbidden)
    monkeypatch.setattr(api.core, "catalogue", forbidden)
    monkeypatch.setattr(api.core, "map_key", lambda _: "fixture-local-only")
    calls = []

    def synthetic(url, config):
        if "/api/data_availability/" in url:
            return (b"data_id,min_date,max_date\nMODIS_SP,2000-11-01,2024-12-31\n"
                    b"VIIRS_SNPP_SP,2012-01-20,2024-12-31\n"), {}
        assert "/api/area/csv/" in url
        source, bbox, days, start = url.split("/")[-4:]
        assert [float(x) for x in bbox.split(",")] == raw["acquisition"]["bbox"]
        calls.append((source, int(days), start))
        modis = source == "MODIS_SP"
        channels = "brightness,bright_t31" if modis else "bright_ti4,bright_ti5"
        text = (f"latitude,longitude,{channels},scan,track,acq_date,acq_time,"
                "satellite,instrument,confidence,version,frp,daynight,type\n")
        if start == "2024-01-01":
            measurement = "Aqua,MODIS,80,61.03,4.07" if modis else "N,VIIRS,n,2,1.75"
            text += f"8.1,-1,330,300,1,1,{start},0230,{measurement},N,0\n"
        return text.encode("utf-8"), {}

    monkeypatch.setattr(api.core, "get_bytes", synthetic)
    preview = workflow.prepare_archive_step(tmp_path, state, cfg, "r", preview=True)
    assert preview["schedule"]["batches"] == 148 and not calls
    publish = workflow.write_new

    def interrupt(path, value):
        if Path(path).name == "archive.json":
            raise InterruptedError("Simulated interruption before workflow publication")
        publish(path, value)

    monkeypatch.setattr(workflow, "write_new", interrupt)
    with pytest.raises(InterruptedError):
        workflow.prepare_archive_step(tmp_path, state, cfg, "r")
    assert len(calls) == 148 and not (state / "archive.json").exists()
    assert {name for name, days, _ in calls if days == 1} == set(workflow.SOURCES.values())
    assert (tmp_path / workflow.ARCHIVE / "test_cache/sp-availability.json").exists()
    monkeypatch.setattr(workflow, "write_new", publish)
    monkeypatch.setattr(api.core, "get_bytes", forbidden)
    monkeypatch.setattr(api.core, "map_key", forbidden)
    archive = workflow.prepare_archive_step(tmp_path, state, cfg, "r")
    manifest = tmp_path / workflow.ARCHIVE / "custom/r/archive-manifest.json"
    assert Path(archive["origin_archive_manifest"]) == manifest
    research = workflow.read(manifest)
    assert len(research["partitions"]) == 2
    for part in research["partitions"]:
        assert part["record_count"] == 1
        assert part["lineage_path"] in {item["path"] for item in archive["source_inventory"]}
        assert len(part["acquisition"]["batches"]) == 74
    admitted = workflow.admit_archive_step(tmp_path, state, cfg, "r", "geo")
    assert admitted == workflow.verify_admission(tmp_path, state, cfg, "r", "geo")
    assert admitted["acquisition_policy"] == raw["acquisition"]
    assert admitted["geography_compatibility"]["full_precision_national"] is True
    assert admitted["bundle_root"] == (workflow.FIRMS / "out/test/r/source_inputs").as_posix()
    bundle = tmp_path / admitted["bundle_root"]
    assert workflow.read(bundle / workflow.AUTHORITY)["acquisition_policy"] == raw["acquisition"]
    runtime = {"io": {"inputs": {"firms_points": {s: {"column_map": {}} for s in workflow.SOURCES}}}}
    workflow.configure_firms_inputs(runtime, tmp_path, admitted)
    for sensor, raw_frp in (("modis", 4.07), ("viirs", 1.75)):
        selected = FirmsSensorInput(**runtime["io"]["inputs"]["firms_points"][sensor])
        panel = tmp_path / workflow.FIRMS
        points = next(panel.glob(selected.file_glob))
        view, evidence = adapt_archive_sp(points=gpd.read_file(points), input_config=selected,
                                          repo_root=panel, sensor=sensor, year=2024, points_path=points)
        assert evidence["frp_values_preserved"] is True
        assert view["FRP"].tolist() == [raw_frp]
    # Both reuse routes must agree with the scientific evidence and the selected policy.
    shutil.copytree(bundle / "data/raw", tmp_path / workflow.FIRMS / "data/raw")
    cfg["firms_archive"].update(mode="bundled")
    reused = workflow.admit_archive_step(tmp_path, tmp_path/"reuse", cfg, "reuse", "geo")
    assert reused["geography_compatibility"] == admitted["geography_compatibility"]
    cfg["firms_archive"].update(mode="existing", manifest=str(manifest))
    replay = workflow.prepare_archive_step(tmp_path, tmp_path/"existing", cfg, "existing")
    assert replay["source_inventory"] == archive["source_inventory"]
    raw["acquisition"]["batch_days"] = 4
    preset.write_text(yaml.safe_dump(raw), encoding="utf-8")
    for mode in ("existing", "bundled"):
        cfg["firms_archive"]["mode"] = mode
        if mode == "bundled":
            cfg["firms_archive"].pop("manifest")
        with pytest.raises(ValueError, match="acquisition policy"):
            workflow.prepare_archive_step(tmp_path, tmp_path/f"wrong_{mode}", cfg, mode)
    lineage = manifest.parent / research["partitions"][0]["lineage_path"]
    lineage.write_bytes(lineage.read_bytes() + b" ")
    with pytest.raises(ValueError, match="lineage"):
        workflow.source_inventory(manifest)


@pytest.mark.parametrize("change", ["sensor", "year", "policy", "fallback", "bbox", "land", "output", "duplicate"])
def test_invalid_area_requests_stop_before_planning(tmp_path, monkeypatch, change):
    cfg, raw, preset = area_project(tmp_path)
    if change == "sensor":
        raw["sources"] = ["MODIS_SP", "VIIRS_NOAA20_SP"]
    elif change == "year":
        raw["years"]["end"] = 2023
    elif change == "policy":
        raw.pop("acquisition")
    elif change == "fallback":
        raw["acquisition"]["allow_country_fallback"] = True
    elif change == "bbox":
        raw["acquisition"]["bbox"] = [-2, 4.4, 1.6, 11.5]
    elif change == "land":
        (tmp_path / cfg["land_mask"]).with_suffix(".dbf").write_bytes(b"changed")
    elif change == "output":
        raw["output_root"] = "../../../../outside"
    preset.write_text(yaml.safe_dump(raw) + ("years: 2024\n" if change == "duplicate" else ""), encoding="utf-8")
    monkeypatch.setattr(workflow, "archive_api", forbidden)
    with pytest.raises(ValueError):
        workflow.prepare_archive_step(tmp_path, tmp_path / "state", cfg, "r", preview=True)
    assert not (tmp_path / "state/archive_plan.json").exists()


@pytest.mark.parametrize("extra", [{}, {"acceptance": {"path": "unrelated.json"}}])
def test_area_cannot_reuse_unverified_bundle(tmp_path, monkeypatch, extra):
    cfg, _, _ = area_project(tmp_path)
    cfg["firms_archive"]["mode"] = "bundled"
    save(tmp_path / workflow.FIRMS / workflow.AUTHORITY, {"schema": intake.SCHEMA, **extra})
    monkeypatch.setattr(workflow, "intake_module", lambda _: intake)
    monkeypatch.setattr(workflow, "archive_api", forbidden)
    with pytest.raises(ValueError, match="complete Archive acceptance"):
        workflow.prepare_archive_step(tmp_path, tmp_path/"state", cfg, "r")


@pytest.mark.parametrize("field", ["output", "sources", "selected_years", "acquisition", "downloads", "geography"])
def test_substituted_effective_configuration_never_downloads(tmp_path, monkeypatch, field):
    cfg, _, _ = area_project(tmp_path)
    api = workflow.archive_api(ROOT)
    original = api.load_config

    def different(*args, **kwargs):
        config = original(*args, **kwargs)
        config[field] = "differs"
        return config

    monkeypatch.setattr(api, "load_config", different)
    monkeypatch.setattr(api, "download", forbidden)
    monkeypatch.setattr(workflow, "archive_api", lambda _: api)
    monkeypatch.setattr(workflow, "intake_module", lambda _: intake)
    with pytest.raises(ValueError, match="Effective Archive configuration"):
        workflow.prepare_archive_step(tmp_path, tmp_path / "state", cfg, "r")


@pytest.mark.parametrize("mutation", [None, "duplicate_json", "unknown_json", "duplicate_yaml",
                                       "mask", "sensor_path", "authority", "acquisition"])
def test_cli_checks_configuration_before_creating_a_plan(tmp_path, monkeypatch, mutation):
    from tools import run_workflow as runner
    import firms_archive_workflow as archive

    cfg, raw, _ = area_project(tmp_path)
    cfg["geo_config"] = "geo_data_prep/configs/example_acz.yaml"
    (tmp_path / cfg["geo_config"]).parent.mkdir(parents=True)
    shutil.copyfile(ROOT / cfg["geo_config"], tmp_path / cfg["geo_config"])
    template = yaml.safe_load((ROOT / workflow.FIRMS / "configs/ghana_full.yaml").read_text(encoding="utf-8"))
    inputs = template["io"]["inputs"]
    if mutation == "mask":
        inputs["land_mask"] = "another_mask.shp"
    elif mutation == "sensor_path":
        inputs["firms_points"]["viirs"]["file_glob"] = "unbound/*.shp"
    elif mutation == "authority":
        inputs["firms_points"]["modis"]["admission_manifest"] = "unbound.json"
    elif mutation == "acquisition":
        inputs["firms_points"]["modis"]["acquisition"] = {"method": "country_annual"}
    elif mutation == "unknown_json":
        cfg["unexpected"] = True
    selected = tmp_path / cfg["firms_config"]
    selected.write_text(yaml.safe_dump(template) + ("io: {}\n" if mutation == "duplicate_yaml" else ""), encoding="utf-8")
    doc = json.dumps(cfg)
    if mutation == "duplicate_json":
        doc = doc[:-1] + ', "study": {}}'
    (tmp_path / "workflow.json").write_text(doc, encoding="utf-8")
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    monkeypatch.setattr(runner, "FIRMS", tmp_path / workflow.FIRMS)
    monkeypatch.setattr(archive, "archive_api", forbidden)
    monkeypatch.setattr(archive, "intake_module", forbidden)
    monkeypatch.setattr(sys, "argv", ["workflow", "--config", "workflow.json", "--run-id", "r", "archive-plan"])
    state = tmp_path / cfg["output_root"] / "r"
    if mutation:
        with pytest.raises(ValueError):
            runner.main()
        assert not state.exists()
        return
    runner.main()
    plan = workflow.read(state / "archive_plan.json")
    assert plan["schedule"]["batches"] == 148
    assert not plan["network_performed"]
    assert plan["settings"]["acquisition_policy"] == raw["acquisition"]
    assert not (tmp_path / workflow.ARCHIVE / "test_cache").exists()
