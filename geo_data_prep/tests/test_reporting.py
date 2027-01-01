"""Verify the approved reporting inputs independently of the raw-layer derivation."""
import json
import math
from pathlib import Path
import shutil

import geopandas as gpd
import pytest
from shapely.affinity import translate
from shapely.geometry import MultiPolygon, Polygon
import yaml

from geo_data_prep.pipeline import (
    PrepError, REPORTING_FILES, _compare_reporting, load_config, run, sha256, verify_reporting_sources,
)

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "configs/example_acz.yaml"


def configuration(tmp_path):
    cfg = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    cfg["project_root"] = str(ROOT)
    cfg["outputs"].update(root=str(tmp_path / "runs"), plots=False, splits=False)
    return cfg


def save(tmp_path, cfg):
    path = tmp_path / "verify.yaml"
    path.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    return path


def test_climatic_reporting_reproduces_the_approved_bytes(tmp_path):
    cfg = configuration(tmp_path)
    source = ROOT / cfg["reporting"]["directory"]
    output = run(save(tmp_path, cfg), "reporting")
    fingerprint = json.loads((output / "inputs_fingerprint.json").read_text())
    verification = json.loads((output / "qa/reporting_verification.json").read_text())
    files = json.loads((output / "outputs_manifest.json").read_text())["files"]
    assert verification["status"] == "PASS"
    assert verification["settings"] == cfg["reporting"]
    assert fingerprint["reporting"]["parts"] == cfg["reporting"]["sha256"]
    for name, comparison in verification["comparisons"].items():
        assert comparison["features"] == (5 if name == "acz.shp" else 260)
        assert comparison["maximum_vertex_distance_m"] <= 1e-6
        assert comparison["maximum_absolute_overlap_difference"] <= 1e-10
        checks = comparison["feature_checks"]
        assert len(checks) == comparison["features"]
        assert max(row["maximum_vertex_distance_m"] for row in checks) == comparison["maximum_vertex_distance_m"]
        if name == "acz.shp":
            assert [row["zone_code"] for row in checks] == ["CZ", "FZ", "GS", "SS", "TZ"]
        else:
            assert all(row["method"] == "ordered" for row in checks)
    for name in REPORTING_FILES:
        relative = "analysis_boundaries/" + name
        assert (output / relative).read_bytes() == (source / name).read_bytes()
        assert files[relative]["sha256"] == cfg["reporting"]["sha256"][name]
    inputs = json.loads((ROOT / "data/inputs_manifest.json").read_text())
    assert len(inputs["files"]) == 30
    for record in inputs["files"]:
        assert sha256(ROOT / "data" / record["path"]) == record["sha256"]


@pytest.mark.parametrize("field, value", [
    ("enabled", "yes"), ("coordinate_tolerance_m", 0.0001), ("overlap_tolerance", 1e-8),
    ("overlap_tolerance", -0.01), ("directory", "../external"), ("sha256", {}), ("unknown", True),
])
def test_reporting_rejects_ambiguous_or_relaxed_settings(tmp_path, field, value):
    cfg = configuration(tmp_path)
    cfg["reporting"][field] = value
    with pytest.raises(PrepError):
        load_config(save(tmp_path, cfg))


@pytest.mark.parametrize("mutation", ["crs", "order", "name", "parent", "overlap", "geometry", "fields"])
def test_repinned_substitutes_must_still_match_derived_layers(mutation):
    cfg = load_config(CONFIG)
    frame = gpd.read_file(ROOT / cfg["reporting"]["directory"] / "districts_within_acz.shp")
    other = frame.copy()
    if mutation == "crs":
        other = other.set_crs("EPSG:32631", allow_override=True)
    elif mutation == "order":
        other = other.iloc[::-1].reset_index(drop=True)
    elif mutation == "name":
        other.loc[0, "dist_name"] = "Unrelated"
    elif mutation == "parent":
        other.loc[0, "zone_id"] = "Unrelated"
    elif mutation == "overlap":
        other.loc[0, "ovl_share"] -= 2e-10
    elif mutation == "geometry":
        other.loc[0, "geometry"] = translate(other.loc[0, "geometry"], xoff=2e-6)
    else:
        other = other.drop(columns="cov_share")
    with pytest.raises(PrepError, match="Reporting"):
        _compare_reporting(frame, other, "districts", cfg["reporting"])


def test_reporting_reuse_checks_all_staged_components(tmp_path):
    cfg = load_config(CONFIG)
    copy = tmp_path / "staged"
    shutil.copytree(ROOT / cfg["reporting"]["directory"], copy)
    verify_reporting_sources(cfg, staged=(copy,))
    (copy / "acz.cpg").write_bytes(b"changed")
    with pytest.raises(PrepError, match="Reporting component"):
        verify_reporting_sources(cfg, staged=(copy,))


def test_invalid_reporting_pin_prevents_any_output(tmp_path):
    cfg = configuration(tmp_path)
    cfg["reporting"]["sha256"]["acz.shp"] = "f" * 64
    with pytest.raises(PrepError, match="Reporting component"):
        run(save(tmp_path, cfg), "invalid")
    assert not (tmp_path / "runs").exists()


def _reorder_polygon(polygon):
    """Rotate the opening vertex and reverse the direction of every ring."""
    def rotate(ring):
        vertices = list(ring.coords)[:-1]
        return (vertices[2:] + vertices[:2])[::-1]

    return Polygon(rotate(polygon.exterior), [rotate(r) for r in reversed(polygon.interiors)])


def _reorder(geometry):
    if geometry.geom_type == "Polygon":
        return _reorder_polygon(geometry)
    return MultiPolygon([_reorder_polygon(p) for p in reversed(geometry.geoms)])


def test_reordered_climatic_zones_have_zero_aligned_distance():
    spec = load_config(CONFIG)["reporting"]
    approved = gpd.read_file(ROOT / spec["directory"] / "acz.shp")
    derived = approved.copy()
    derived["geometry"] = derived.geometry.map(_reorder)
    before = (derived.geometry.to_wkb().tolist(), approved.geometry.to_wkb().tolist())
    evidence = _compare_reporting(derived, approved, "acz.shp", spec)
    assert evidence["maximum_vertex_distance_m"] == 0
    checks = evidence["feature_checks"]
    assert [row["zone_code"] for row in checks] == ["CZ", "FZ", "GS", "SS", "TZ"]
    assert checks[0]["rings"] == 2 and checks[1]["parts"] == 2
    for row in checks:
        assert row["method"] == "normalised_exact" and not row["ordered_match"]
        assert row["topological_equal"] and row["symmetric_difference_m2"] == 0
    assert before == (derived.geometry.to_wkb().tolist(), approved.geometry.to_wkb().tolist())
    with pytest.raises(PrepError, match="Reporting attributes differ"):
        _compare_reporting(derived.iloc[::-1].reset_index(drop=True), approved, "acz.shp", spec)


def _layer(geom, district=False):
    columns = {"zone_id": ["coastal_zone"], "zone_code": ["CZ"]}
    if district:
        columns.update(dist_id=["district_1"], ovl_share=[0.75])
    return gpd.GeoDataFrame(columns, geometry=[geom], crs="EPSG:32630")


SHELL = [(0, 0), (8, 0), (8, 8), (0, 8)]
HOLES = [[(1, 1), (3, 1), (3, 3), (1, 3)], [(5, 5), (7, 5), (7, 7), (5, 7)]]
ZONE = Polygon(SHELL, HOLES)


def test_exact_hole_reordering_is_accepted_only_for_dissolved_zones():
    spec = load_config(CONFIG)["reporting"]
    changed = Polygon(SHELL, HOLES[::-1])
    result = _compare_reporting(_layer(changed), _layer(ZONE), "acz.shp", spec)
    assert result["feature_checks"][0]["method"] == "normalised_exact"
    with pytest.raises(PrepError, match="district_1"):
        _compare_reporting(_layer(changed, True), _layer(ZONE, True), "districts_within_acz.shp", spec)


@pytest.mark.parametrize("altered", [
    Polygon(SHELL[:1] + [(1, 0)] + SHELL[1:], HOLES),
    Polygon(SHELL[:1] + SHELL, HOLES),
    Polygon(SHELL, HOLES[:1]),
    Polygon(SHELL, HOLES + [[(4, 1), (5, 1), (5, 2), (4, 2)]]),
    MultiPolygon([ZONE]),
    MultiPolygon([ZONE, Polygon([(9, 0), (10, 0), (9, 1)])]),
    translate(_reorder(ZONE), xoff=1e-8),
    Polygon([(0, 0), (8, 8), (8, 0), (0, 8)]),
    Polygon([(0, 0), (math.inf, 0), (1, 1)]),
    Polygon([(x, y, 1) for x, y in SHELL]),
    Polygon(),
    None,
])
@pytest.mark.parametrize("side", ["approved", "derived"])
def test_reject_changed_or_invalid_zone(altered, side):
    values = [_layer(ZONE), _layer(altered)]
    if side == "derived":
        values.reverse()
    with pytest.raises(PrepError, match="coastal_zone"):
        _compare_reporting(*values, "acz.shp", load_config(CONFIG)["reporting"])


@pytest.mark.parametrize("position", ["below", "at", "above"])
def test_ordered_vertex_distance_boundary(position):
    spec = load_config(CONFIG)["reporting"]
    tolerance = spec["coordinate_tolerance_m"]
    delta = {"below": math.nextafter(tolerance, 0), "at": tolerance,
             "above": math.nextafter(tolerance, math.inf)}[position]
    changed = Polygon([(delta, 0)] + SHELL[1:], HOLES)
    if position == "above":
        with pytest.raises(PrepError, match="coastal_zone"):
            _compare_reporting(_layer(changed), _layer(ZONE), "acz.shp", spec)
    else:
        result = _compare_reporting(_layer(changed), _layer(ZONE), "acz.shp", spec)
        assert result["maximum_vertex_distance_m"] == delta
        assert result["feature_checks"][0]["method"] == "ordered"


@pytest.mark.parametrize("side", ["approved", "derived"])
@pytest.mark.parametrize("bad", [math.nan, math.inf])
def test_reject_nonfinite_overlap_in_either_layer(side, bad):
    first = _layer(ZONE, True).iloc[[0, 0]].reset_index(drop=True)
    first.loc[1, "dist_id"] = "district_2"
    second = first.copy()
    target = first if side == "derived" else second
    target.loc[1, "ovl_share"] = bad
    with pytest.raises(PrepError, match="overlap"):
        _compare_reporting(first, second, "districts_within_acz.shp", load_config(CONFIG)["reporting"])
