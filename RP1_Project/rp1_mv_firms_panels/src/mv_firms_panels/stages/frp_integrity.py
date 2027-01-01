"""Reconcile VIIRS daily and monthly fire radiative power with the archived trace.

The count and FRP streams choose their representatives independently. Keep one
row per zero-valued observation ID and identify each stream that retained it.
Daily QA includes only days on which the eligible FRP stream contains a zero.
Power is in MW, calendar days are UTC and coordinates are WGS84 degrees.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import logging
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

from mv_firms_panels.core.hashing import sha256_file
from mv_firms_panels.core.time_spine import validate_yyyymm
from mv_firms_panels.io.writers import write_json


OBS = "viirs_zero_frp_observations.csv"
DAYS = "viirs_zero_frp_daily_summary.csv"
SUMMARY = "viirs_frp_integrity_summary.json"
SCHEMA = "viirs-frp-integrity-v1"
OBS_COLUMNS = (
    "run_id", "sensor", "year", "obs_id", "acq_datetime_utc", "source_file",
    "latitude", "longitude", "coordinate_source", "conf_cat", "frp_mw",
    "district_id", "acz_id", "count_stream", "frp_stream", "eligible_frp", "disposition",
)
DAY_COLUMNS = (
    "run_id", "sensor", "level", "unit_id", "date_utc", "zero_observations",
    "positive_observations", "maximum_frp_mw", "all_eligible_values_zero",
)
TRACE_COLUMNS = (
    "run_id", "sensor", "year", "source_file", "obs_id", "stream", "level",
    "unit_id", "dedup_key", "acq_datetime_utc", "conf_cat", "frp_mw",
)


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _checked(root: Path, entry: dict, *, expected: Path | None = None) -> Path:
    rel = Path(entry["path"])
    file = (root / rel).resolve()
    if (rel.is_absolute() or not file.is_relative_to(root.resolve())
            or (expected is not None and file != expected.resolve())
            or not file.is_file() or sha256_file(file) != entry["sha256"]):
        raise ValueError(f"VIIRS FRP evidence path or hash mismatch for {rel}")
    return file


def _traces(root: Path, qa: Path, policy: dict):
    """Require each annual trace to match both preparation receipts."""
    window = policy["effective_time_window"]
    first, last = window["start_yyyymm"], window["end_yyyymm"]
    validate_yyyymm(first)
    validate_yyyymm(last)
    parts = policy["steps"]["read_fires_canonical"]["partitions"]
    years = [int(part["year"]) for part in parts]
    if not years or len(years) != len(set(years)) or first > last or not (
        set(range(first // 100, last // 100 + 1)) <= set(years)
    ):
        raise ValueError("VIIRS FRP trace years are missing or duplicated")
    for part in sorted(parts, key=lambda part: int(part["year"])):
        year = int(part["year"])
        if year < first // 100 or year > last // 100:
            continue
        receipt = _read(qa / f"prepare_year_viirs_{year}_manifest.json")
        prep = _read(_checked(root, receipt["qa_summary_json"],
                              expected=qa / f"prepare_year_viirs_{year}_summary.json"))
        trace = prep["source_observation_trace_csv"]
        if (any(row["run_id"] != policy["run_id"] or row["year"] != year or row["sensor"] != "viirs"
                for row in (receipt, prep)) or receipt["source_observation_trace_csv"] != trace):
            raise ValueError(f"VIIRS FRP trace identity mismatch for {year}")
        path = _checked(root, trace, expected=qa / f"source_observation_trace_viirs_{year}.csv")
        # Replay can run without a configuration file. Check the original point
        # family and both stream partitions against their preparation records.
        source = prep["source_file"]
        identity = prep["source_file_identity"]
        files = [_checked(root, item) for item in identity]
        if len(files) != len(set(files)) or (root / source).resolve() not in files:
            raise ValueError(f"VIIRS source family mismatch for {year}")
        for field, prefix in (("fires_canonical_csv", ""), ("fires_frp_canonical_csv", "frp_")):
            entry = receipt[field]
            if any(entry[k] != part[prefix + k] for k in ("path", "sha256")):
                raise ValueError(f"VIIRS {field} partition mismatch for {year}")
            _checked(root, entry)
        yield year, path, trace, source, identity


def _zero_observation(records: dict, row: tuple, threshold: float) -> None:
    run_id, sensor, year, source, obs_id, stream, level, unit, key, stamp, conf, _, *coords = row
    # Saved traces can identify locations at the precision used for deduplication.
    lat, lon = map(float, coords or key.split("|")[-2:])
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("Invalid coordinates for a zero-FRP observation")
    fields = dict(run_id=run_id, sensor=sensor, year=year, source_file=source, obs_id=obs_id,
                  latitude=lat, longitude=lon, coordinate_source="observation" if coords else "dedup_key",
                  acq_datetime_utc=stamp, conf_cat=conf, frp_mw=0.0)
    rec = records.setdefault(obs_id, {**fields, "count_stream": False, "frp_stream": False})
    field = f"{level}_id"
    if any(rec[k] != v for k, v in fields.items()) or rec.get(field, unit) != unit:
        raise ValueError(f"Conflicting VIIRS zero observation {obs_id}")
    if field in OBS_COLUMNS:
        rec[field] = unit
    rec[f"{stream}_stream"] = True
    rec["eligible_frp"] = rec["frp_stream"] and threshold == 0
    rec["disposition"] = (
        "included_in_daily_maximum" if rec["eligible_frp"] else
        "below_configured_minimum" if rec["frp_stream"] else
        "confidence_excluded" if conf == "l" else "count_stream_only"
    )


def _replay_year(path, *, year, source, policy, trace, observations, days, counts):
    """Stream the observation trace independently of the panel aggregation code."""
    start = policy["effective_time_window"]["start_yyyymm"]
    end = policy["effective_time_window"]["end_yyyymm"]
    threshold = float(policy["steps"]["frp"]["min_frp_mw"])
    if not math.isfinite(threshold) or threshold < 0:
        raise ValueError("Invalid VIIRS minimum FRP")
    totals, zeros = Counter(), Counter()
    dates = set()
    processed = 0
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        header = tuple(next(reader, ()))
        if header not in (TRACE_COLUMNS, TRACE_COLUMNS + ("latitude", "longitude")):
            raise ValueError(f"Unexpected VIIRS trace columns in {path.name}")
        for row in reader:
            processed += 1
            rid, sensor, sy, src, obs, stream, level, unit, _, stamp, conf, value = row[:12]
            if (len(row) != len(header) or rid != policy["run_id"] or sensor != "viirs"
                    or sy != str(year) or src != source or not obs or not unit or not level
                    or stream not in ("count", "frp") or conf not in ("l", "n", "h")
                    or (stream == "frp" and conf == "l")):
                raise ValueError(f"Invalid VIIRS trace identity or eligibility at {path.name}:{reader.line_num}")
            power = float(value)
            if not math.isfinite(power) or power < 0:
                raise ValueError(f"Invalid VIIRS power at {path.name}:{reader.line_num}")
            day = stamp[:10]
            if day not in dates:
                if date.fromisoformat(day).year != year:
                    raise ValueError("VIIRS trace date outside its annual partition")
                dates.add(day)
            month = year * 100 + int(day[5:7])
            if not start <= month <= end:
                continue
            totals[stream, level] += 1
            if power == 0:
                zeros[stream, level] += 1
                _zero_observation(observations, row, threshold)
            if stream == "count":
                counts[level, unit, month, conf] += 1
            elif power >= threshold:
                key = (level, unit, day)
                daily = days.get(key)
                if daily is None:
                    daily = days[key] = [0, 0, 0.0]
                daily[0 if power == 0 else 1] += 1
                if power > daily[2]:
                    daily[2] = power
    if processed != trace["rows"]:
        raise ValueError(f"VIIRS trace row count differs for {year}")
    return {
        "year": year, "sensor": "viirs", "source_file": source, "trace": trace,
        "streams": {stream: {level: {"rows": totals[stream, level], "zeros": zeros[stream, level]}
                              for level in sorted({key[1] for key in totals} | {"district", "acz"})}
                    for stream in ("count", "frp")},
    }


def _reconcile(panel: pd.DataFrame, run_id: str, days: dict, counts: Counter):
    """Check the sparse table, including months with counts but no eligible FRP."""
    monthly = defaultdict(list)
    affected = []
    for (level, unit, day), (zeros, positives, maximum) in sorted(days.items()):
        month = int(day[:7].replace("-", ""))
        monthly[level, unit, month].append(maximum)
        if zeros:
            affected.append(dict(zip(DAY_COLUMNS, (run_id, "viirs", level, unit, day, zeros,
                                                    positives, maximum, maximum == 0), strict=True)))
    keys = set(monthly) | {key[:3] for key in counts}
    reconciled = Counter()
    for row in panel.itertuples(index=False):
        key = row.level, row.unit_id, row.yyyymm
        if row.run_id != run_id or key not in keys:
            raise ValueError(f"Unexpected or duplicate VIIRS monthly record {key}")
        keys.remove(key)
        expected = tuple(counts[(*key, c)] for c in ("l", "n", "h"))
        if (row.viirs_det_low, row.viirs_det_nominal, row.viirs_det_high) != expected or (
            row.viirs_det_nh != expected[1] + expected[2]
        ):
            raise ValueError(f"Detection counts disagree with VIIRS trace for {key}")
        maxima = monthly.get(key, [])
        total = math.fsum(maxima)
        if (row.viirs_frp_active_days != len(maxima)
                or not math.isclose(row.viirs_frp_sum_daily_max_mw, total, rel_tol=1e-11, abs_tol=1e-10)):
            raise ValueError(f"Active days or sum of maxima disagree with VIIRS trace for {key}")
        if not maxima:
            if not pd.isna(row.viirs_frp_mean_mw) or not pd.isna(row.viirs_frp_p95_daily_max_mw):
                raise ValueError(f"No eligible active days require missing FRP mean and percentile for {key}")
            continue
        mean, p95 = row.viirs_frp_mean_mw, row.viirs_frp_p95_daily_max_mw
        if (pd.isna(mean) or pd.isna(p95)
                or not math.isclose(mean, total / len(maxima), rel_tol=1e-11, abs_tol=1e-10)
                or not math.isclose(p95, float(np.percentile(maxima, 95)), rel_tol=1e-11, abs_tol=1e-10)):
            raise ValueError(f"Monthly FRP disagrees with VIIRS trace for {key}")
        reconciled[row.level] += 1
    if keys:
        raise ValueError(f"VIIRS monthly panel omits {len(keys)} observed unit-months")
    return affected, dict(reconciled)


def _model_check(path: Path, panel: pd.DataFrame, paired_start: int) -> dict:
    """Validate positive log inputs after BA2012 support has been joined."""
    cols = ["level", "unit_id", "yyyymm", "viirs_det_primary", "viirs_frp_mean_mw",
            "modis_burnable_km2_union_ba2012"]
    merged = pd.read_csv(path, usecols=cols, dtype={"unit_id": str})
    paired = merged.loc[merged.yyyymm >= paired_start]
    if (paired.empty or not paired.level.eq("district").all()
            or paired.duplicated(["unit_id", "yyyymm"]).any()):
        raise ValueError("Expected a unique district panel covering the paired period")
    if (not np.isfinite(paired.modis_burnable_km2_union_ba2012).all()
            or (paired.modis_burnable_km2_union_ba2012 < 0).any()):
        raise ValueError("RQ3 burnable support is missing or invalid")
    supported = paired.loc[paired.modis_burnable_km2_union_ba2012 > 0]
    selected = supported.loc[supported.viirs_det_primary > 0]
    observed = panel.loc[(panel.level == "district") & (panel.yyyymm >= paired_start)].set_index(
        ["unit_id", "yyyymm"]
    )
    if selected.empty or not np.isfinite(selected.viirs_frp_mean_mw).all() or (selected.viirs_frp_mean_mw <= 0).any():
        raise ValueError("RQ3 log inputs require finite positive VIIRS mean FRP")
    keys = paired.set_index(["unit_id", "yyyymm"]).index
    if not observed.index.isin(keys).all():
        raise ValueError("RQ3 district panel omits observed VIIRS unit-months")
    match = observed.reindex(keys)
    if (not np.allclose(paired.viirs_frp_mean_mw, match.viirs_frp_mean_mw,
                        rtol=1e-11, atol=1e-10, equal_nan=True)
            or not np.array_equal(paired.viirs_det_primary, match.viirs_det_nh.fillna(0))):
        raise ValueError("RQ3 FRP or counts disagree with the VIIRS sensor panel")
    return {"status": "PASS", "positive_model_rows": len(selected), "paired_start": paired_start,
            "paired_rows_with_burnable_support": len(supported),
            "district_panel_sha256": sha256_file(path)}


def _write_rows(path: Path, columns, records) -> dict:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)
    return {"path": path.name, "sha256": sha256_file(path), "rows": len(records)}


def build_integrity(*, repo_root: Path, run_dir: Path, policy: dict, panel: pd.DataFrame,
                    panel_sha256: str, output_dir: Path, analysis_panel: Path | None = None,
                    paired_start: int | None = None) -> dict:
    """Write complete QA only after the evidence and every monthly aggregate agree."""
    run_id = policy["run_id"]
    if policy["sensor"] != "viirs" or run_id != run_dir.name:
        raise ValueError("VIIRS FRP run identity mismatch")
    observations, days, counts, years = {}, {}, Counter(), []
    for year, path, trace, source, identity in _traces(repo_root, run_dir / "qa", policy):
        result = _replay_year(path, year=year, source=source, policy=policy, trace=trace,
                              observations=observations, days=days, counts=counts)
        result["source_file_identity"] = identity
        years.append(result)
    affected, reconciled = _reconcile(panel, run_id, days, counts)
    model = {"status": "AWAITING_BURNABLE_SUPPORT"}
    if analysis_panel is not None:
        if paired_start is None:
            raise ValueError("The paired period is required with an analysis panel")
        validate_yyyymm(paired_start)
        window = policy["effective_time_window"]
        if not window["start_yyyymm"] <= paired_start <= window["end_yyyymm"]:
            raise ValueError("The paired start must lie within the VIIRS time window")
        model = _model_check(analysis_panel, panel, paired_start)
    zero_days = sum(row["all_eligible_values_zero"] for row in affected)
    if zero_days:
        logging.getLogger(__name__).warning("%d VIIRS unit-days have a zero maximum FRP", zero_days)
    records = sorted(observations.values(), key=lambda x: (x["acq_datetime_utc"], x["obs_id"]))
    summary = {
        "schema": SCHEMA, "status": "WARN" if zero_days else "PASS", "run_id": run_id,
        "sensor": "viirs", "panel_sha256": panel_sha256, "annual_traces": years,
        "effective_time_window": policy["effective_time_window"],
        "min_frp_mw": policy["steps"]["frp"]["min_frp_mw"],
        "zero_observations": len(records), "zero_count_stream": sum(r["count_stream"] for r in records),
        "zero_frp_stream": sum(r["frp_stream"] for r in records),
        "affected_days": dict(Counter(r["level"] for r in affected)),
        "days_with_zero_maximum": zero_days, "reconciled_monthly_means": reconciled,
        "warnings": ["An eligible unit-day has no positive FRP reading."] if zero_days else [],
        "model_inputs": model,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output_dir) as staging:
        tmp = Path(staging)
        summary["files"] = [_write_rows(tmp / OBS, OBS_COLUMNS, records),
                            _write_rows(tmp / DAYS, DAY_COLUMNS, affected)]
        write_json(obj=summary, path=tmp / SUMMARY)
        for name in (OBS, DAYS, SUMMARY):
            (tmp / name).replace(output_dir / name)
    return summary


def integrity_evidence(run_dir: Path, policy: dict, panel_sha256: str) -> list[Path]:
    """Reject missing, altered or cross-run reports during combination and reuse."""
    folder = run_dir / "qa"
    entry = policy["steps"].get("viirs_frp_integrity")
    if not entry:
        raise ValueError("Missing VIIRS FRP integrity evidence")
    path = _checked(folder, entry, expected=folder / SUMMARY)
    data = _read(path)
    if (data["schema"] != SCHEMA or data["run_id"] != run_dir.name or data["run_id"] != policy["run_id"]
            or data["panel_sha256"] != panel_sha256 or data["effective_time_window"] != policy["effective_time_window"]
            or data["sensor"] != "viirs" or data["status"] != entry["status"]
            or data["min_frp_mw"] != policy["steps"]["frp"]["min_frp_mw"]
            or data["status"] not in {"PASS", "WARN"} or [e["path"] for e in data["files"]] != [OBS, DAYS]):
        raise ValueError("Inconsistent VIIRS FRP integrity evidence")
    return [path] + [_checked(folder, item) for item in data["files"]]


def main() -> None:
    """Regenerate QA in a fresh directory using a completed VIIRS archive run."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--analysis-panel", type=Path, help="Merged district CSV for the RQ3 log-input check")
    parser.add_argument("--paired-start", type=int, help="First paired month as YYYYMM")
    args = parser.parse_args()
    run_dir, dest = args.run_dir.resolve(), args.output_dir.resolve()
    if dest.exists() or dest.is_relative_to(run_dir):
        parser.error("Choose a fresh output directory outside the completed run")
    if (args.analysis_panel is None) != (args.paired_start is None):
        parser.error("Specify --analysis-panel and --paired-start together")
    receipt = _read(run_dir / "qa" / "aggregate_monthly_viirs_manifest.json")
    entry = receipt["panel_sensor_monthly"]
    root = run_dir
    # Manifest paths are relative to the panel component, regardless of nesting depth.
    while root != root.parent and (root / receipt["qa_summary_json"]["path"]).resolve() != (
        run_dir / "qa" / "aggregate_monthly_viirs_summary.json"
    ):
        root = root.parent
    if root == root.parent:
        parser.error("Cannot identify the component root from this run")
    policy = _read(_checked(root, receipt["qa_summary_json"],
                            expected=run_dir / "qa" / "aggregate_monthly_viirs_summary.json"))
    panel_path = _checked(root, entry)
    if not panel_path.is_relative_to(run_dir):
        parser.error("VIIRS sensor panel outside the selected run")
    panel = pd.read_csv(panel_path, dtype={"unit_id": str, "run_id": str})
    report = build_integrity(repo_root=root, run_dir=run_dir, policy=policy, panel=panel,
                              panel_sha256=entry["sha256"], output_dir=dest,
                              analysis_panel=args.analysis_panel, paired_start=args.paired_start)
    print(json.dumps({k: v for k, v in report.items() if k != "annual_traces"}, indent=2))


if __name__ == "__main__":
    main()

