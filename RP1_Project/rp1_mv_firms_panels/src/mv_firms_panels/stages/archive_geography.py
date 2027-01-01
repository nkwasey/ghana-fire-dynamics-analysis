"""Reconcile Archive labels against the retained, authoritative panel assignments.

Run only after validating the preparation receipts. Do not reassign points or
modify measurements. Process one annual source at a time, using its observation
IDs to count a detection just once even if both VIIRS streams retained it.
"""

from __future__ import annotations

import csv
import json
import tempfile
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from mv_firms_panels.core.hashing import sha256_file
from mv_firms_panels.core.input_profiles import ARCHIVE_PROFILE
from mv_firms_panels.io.writers import write_json
from mv_firms_panels.stages.prepare_year import _build_dedup_key

CROSSWALK = "archive_panel_geography.csv"
SUMMARY = "archive_panel_geography_summary.json"
LEVELS = {"district": "district", "acz": "zone"}
DISTANCE_CRS = "EPSG:32630"
COLUMNS = [
    "sensor", "year", "obs_id", "acq_datetime_utc", "longitude", "latitude",
    "confidence", "frp_mw", "count_trace", "viirs_frp_trace",
    "archive_boundary_decimal_places", "panel_boundary_precision",
    "archive_district", "panel_district", "district_status", "panel_district_boundary_distance_m",
    "archive_acz", "panel_acz", "acz_status", "panel_acz_boundary_distance_m",
]


def applies(cfg) -> bool:
    """The Ghana experiment has both reporting levels and Archive point inputs."""
    inputs = cfg.io.inputs
    return (LEVELS.keys() <= {p.level for p in inputs.polygons}
            and any(s.input_profile == ARCHIVE_PROFILE for s in inputs.firms_points.values()))


def _validate_linkage(points, trace, qa, receipt):
    """Check identity, stream populations and the source keys behind the trace."""
    sensor = qa["sensor"]
    expected = {k: str(qa[k]) for k in ("sensor", "year", "run_id", "source_file")}
    if any(not trace[k].eq(value).all() for k, value in expected.items()):
        raise ValueError("Observation trace has the wrong source, year, sensor or run")
    if (points.crs is None or points.crs.to_epsg() != 4326
            or len(points) != qa["archive_record_profile"]["n_points"]):
        raise ValueError("Unexpected Archive CRS or source size")
    ids = pd.Index(points["obs_id"])
    if ids.hasnans or not ids.is_unique or ids.astype(str).str.strip().isin([""]).any():
        raise ValueError("Archive observation IDs must be present and unique")
    pos = ids.get_indexer(trace["obs_id"])
    if (pos < 0).any():
        raise ValueError("Observation trace contains an unknown Archive ID")
    populations = {"count": qa["steps"]["polygon_join"]["n_rows_total"]}
    if sensor == "viirs":
        populations["frp"] = receipt["fires_frp_canonical_csv"]["rows"]
    if (len(trace) != qa["source_observation_trace_csv"]["rows"]
            or not trace["stream"].isin(populations).all()
            or not trace["level"].isin(qa["steps"]["polygon_join"]["levels"]).all()
            or any(trace["stream"].eq(s).sum() != n for s, n in populations.items())):
        raise ValueError("Trace coverage differs from the prepared streams")
    if trace.duplicated(["stream", "level", "obs_id"]).any():
        raise ValueError("Duplicate observation within a trace stream and level")

    # Recreate the preparation key to reject an ID attached to a different
    # acquisition or point, even if that ID also occurs in the source file.
    dedup = qa["steps"]["dedup"]
    keys = _build_dedup_key(
        sensor=sensor, acq_date=points["acq_date"],
        acq_time_utc=points["time_utc"].str.replace(":", "", regex=False),
        lat=points.geometry.y, lon=points.geometry.x,
        satellite=points["platform"].replace({"Suomi-NPP": "N"}),
        decimals=dedup["latlon_round_decimals"],
        include_satellite=dedup["include_satellite_in_key"],
    )
    stamps = points["acq_date"] + "T" + points["time_utc"] + ":00Z"
    if (not np.array_equal(keys.to_numpy()[pos], trace["dedup_key"])
            or not np.array_equal(stamps.to_numpy()[pos], trace["acq_datetime_utc"])
            or not (pd.to_numeric(points["fire_type"]).to_numpy()[pos] == 0).all()
            or not np.allclose(points["frp_mw"].to_numpy()[pos], trace["frp_mw"], rtol=1e-12, atol=1e-12)):
        raise ValueError("Observation trace does not match the Archive measurement")
    return pos


def _archive_precision(root: Path, qa: dict) -> int | None:
    """Use the producer's declared geographic precision where it is available."""
    references = [item for item in qa["input_profile_evidence"]["source_evidence"]
                  if item.get("role") == "producer_geography_provenance"]
    if not references:
        return None
    if len(references) != 1:
        raise ValueError("Ambiguous Archive geography metadata")
    reference = references[0]
    path = root / reference["path"]
    if sha256_file(path) != reference["sha256"]:
        raise ValueError("Archive geography metadata changed")
    places = json.loads(path.read_text(encoding="utf-8")).get("coordinate_precision_decimal_places")
    if places is not None and (type(places) is not int or places < 0):
        raise ValueError("Invalid Archive geometry precision")
    return places


def _annual(root: Path, qa: dict, receipt: dict, boundaries: dict):
    points = gpd.read_file(root / qa["source_file"], columns=[
        "obs_id", "district", "zone", "acq_date", "time_utc", "platform",
        "fire_type", "confidence", "frp_mw",
    ])
    trace = pd.read_csv(
        root / qa["source_observation_trace_csv"]["path"], keep_default_na=False,
        usecols=["run_id", "sensor", "year", "source_file", "obs_id", "stream", "level",
                 "unit_id", "dedup_key", "acq_datetime_utc", "frp_mw"],
        dtype=str,
    )
    trace["frp_mw"] = pd.to_numeric(trace["frp_mw"])
    pos = _validate_linkage(points, trace, qa, receipt)
    panel = {}
    status = {}
    streams = {s: np.zeros(len(points), dtype=bool) for s in ("count", "frp")}
    totals = {"trace_rows": len(trace)}
    for level, field in LEVELS.items():
        units = np.full(len(points), "", dtype=object)
        for stream, retained in streams.items():
            mask = (trace["level"].eq(level) & trace["stream"].eq(stream)).to_numpy()
            idx = pos[mask]
            labels = trace.loc[mask, "unit_id"]
            if stream == "count":
                dropped = qa["steps"]["polygon_join"]["dropped_unmatched_by_level"][level]
                if len(idx) + dropped != qa["steps"]["dedup"]["n_kept"]:
                    raise ValueError(f"Unaccounted count observations at {level}")
            if not labels.isin(boundaries[level].index).all():
                raise ValueError(f"Unknown panel unit at {level}")
            if ((units[idx] != "") & (units[idx] != labels.to_numpy())).any():
                raise ValueError(f"Conflicting panel assignments across streams at {level}")
            retained[idx] = True
            units[idx] = labels.to_numpy()
        panel[level] = units
        archive = points[field].fillna("").astype(str).str.strip().to_numpy()
        flags = np.select(
            [units == "", archive == "", units != archive],
            ["unassigned", "missing_archive", "different"], default="match",
        )
        status[level] = flags
        totals[f"{level}_assigned"] = int((units != "").sum())
        totals[f"{level}_different"] = int((flags == "different").sum())
        totals[f"{level}_missing_archive"] = int((flags == "missing_archive").sum())

    seen = streams["count"] | streams["frp"]
    exceptions = seen & ((status["district"] != "match") | (status["acz"] != "match"))
    totals.update(
        observations=int(seen.sum()), count_observations=int(streams["count"].sum()),
        viirs_frp_observations=int(streams["frp"].sum()), exceptions=int(exceptions.sum()),
    )
    precision = _archive_precision(root, qa)
    projected = points.geometry.loc[exceptions].to_crs(DISTANCE_CRS)
    records = []
    for i, projected_point in projected.items():
        point = points.loc[i]
        row = {
            "sensor": qa["sensor"], "year": qa["year"], "obs_id": point.obs_id,
            "acq_datetime_utc": f"{point.acq_date}T{point.time_utc}:00Z",
            "longitude": point.geometry.x, "latitude": point.geometry.y,
            "archive_boundary_decimal_places": precision, "panel_boundary_precision": "native",
            "confidence": point.confidence, "frp_mw": point.frp_mw,
            "count_trace": int(streams["count"][i]), "viirs_frp_trace": int(streams["frp"][i]),
        }
        for level, field in LEVELS.items():
            unit = panel[level][i]
            row[f"archive_{level}"] = "" if pd.isna(point[field]) else point[field]
            row[f"panel_{level}"] = unit
            row[f"{level}_status"] = status[level][i]
            if unit:
                distance = boundaries[level].loc[unit].distance(projected_point)
                row[f"panel_{level}_boundary_distance_m"] = f"{distance:.9f}"
        records.append(row)
    return totals, records


def reconcile(*, repo_root: Path, output_dir: Path, run_id: str, polygons, partitions):
    """Write the deterministic exception ledger and counts for verified annual inputs."""
    boundaries = {}
    crs = {}
    for polygon in polygons:
        if polygon.level not in LEVELS:
            continue
        key = polygon.unit_id_field
        layer = gpd.read_file(repo_root / polygon.path, columns=[key])
        crs[polygon.level] = layer.crs.to_string()
        layer[key] = layer[key].astype(str)
        boundaries[polygon.level] = layer.set_index(key, verify_integrity=True).to_crs(DISTANCE_CRS).boundary

    annual = []
    rows = []
    seen = set()
    for qa, receipt in sorted(partitions, key=lambda pair: (pair[0]["sensor"], pair[0]["year"])):
        pair = qa["sensor"], qa["year"]
        if pair in seen or qa["run_id"] != run_id:
            raise ValueError("Unexpected or duplicate Archive partition")
        seen.add(pair)
        try:
            counts, records = _annual(repo_root, qa, receipt, boundaries)
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"{pair[0]} {pair[1]} geography reconciliation failed: {exc}") from exc
        annual.append({"sensor": pair[0], "year": pair[1], "counts": counts})
        rows.extend(sorted(records, key=lambda record: record["obs_id"]))
    if not annual:
        raise ValueError("Missing Archive partitions for geography reconciliation")

    totals = {k: sum(a["counts"][k] for a in annual) for k in annual[0]["counts"]}
    overview = {
        "status": "REVIEW" if rows else "PASS", "assignment_authority": "panel_reporting_polygons",
        "partitions": len(annual), "totals": totals,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output_dir) as scratch:
        csv_path = Path(scratch) / CROSSWALK
        with csv_path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        summary_path = Path(scratch) / SUMMARY
        write_json(path=summary_path, obj={
            "schema": "archive_panel_geography_v1", "run_id": run_id, **overview,
            "scope": "prepared_annual_observation_traces", "annual": annual,
            "archive_crs": "EPSG:4326", "reporting_layer_crs": crs, "distance_crs": DISTANCE_CRS,
            "crosswalk": {"file": CROSSWALK, "rows": len(rows), "sha256": sha256_file(csv_path)},
        })
        csv_path.replace(output_dir / CROSSWALK)
        summary_path.replace(output_dir / SUMMARY)
    return overview
