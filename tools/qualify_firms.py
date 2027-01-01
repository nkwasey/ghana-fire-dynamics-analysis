"""Inspect the two-source request plan, run bounded live checks or audit AF exports.

Run in a dedicated source checkout. No analysis, notebook or scan is invoked.
"""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
from getpass import getpass
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import firms_archive_workflow as archive


def require(ok, message):
    if not ok:
        raise ValueError(message)


def local(name):
    path = (ROOT / name).resolve()
    require(ROOT in path.parents, "Path outside the qualification checkout")
    return path


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def publish(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    with tmp.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, indent=2, allow_nan=False)
        stream.write("\n")
    tmp.replace(path)


def measurements(batch, downloads):
    path = (Path(downloads) / batch["file"]).resolve()
    require(Path(downloads).resolve() in path.parents, "Batch path escapes cache")
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == batch["sha256"], "Raw batch checksum mismatch")
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    require(len(rows) == batch["rows"], "Batch row count mismatch")
    return rows


def diagnostic_rows(rows, case):
    matches = []
    for number, row in enumerate(rows, 1):
        if (row["acq_date"] == case["date"] and row["acq_time"].zfill(4) == case["time"]
                and float(row["latitude"]) == case["latitude"]
                and float(row["longitude"]) == case["longitude"]):
            require(row["confidence"].lower() == case["confidence"] and int(row["type"]) == 0,
                    "Diagnostic observation changed confidence or type")
            matches.append({"row": number, "frp_raw": row["frp"], "frp_mw": float(row["frp"])})
    return matches


def probes(api, config, spec, state):
    result = {"schema": "obj1-firms-probes-v1", "status": "INCOMPLETE", "intervals": [], "observations": []}
    receipt = state / "probe_report.json"
    matches = [0] * len(spec["diagnostics"])
    publish(receipt, result)
    for sensor, start, end in spec["probes"]:
        print("Checking", sensor, start, end, flush=True)
        info = api.probe(config, sensor, start, end)
        interval = {"source": sensor, "start": start, "end": end, "batches": []}
        result["intervals"].append(interval)
        for batch in info["batches"]:
            rows = measurements(batch, config["downloads"])
            interval["batches"].append({**batch, "versions": sorted({r["version"] for r in rows})})
            if sensor != "VIIRS_SNPP_SP":
                continue
            for i, case in enumerate(spec["diagnostics"]):
                if batch["checked_start"] <= case["date"] <= batch["checked_end"]:
                    found = diagnostic_rows(rows, case)
                    values = sorted(r["frp_mw"] for r in found)
                    result["observations"].append({"case": case, "batch_sha256": batch["sha256"],
                                                   "measurements": found, "agreement": values == sorted(case["area_mw"])})
                    matches[i] += 1
        publish(receipt, result)
    ok = (all(row["agreement"] for row in result["observations"])
          and matches == [case["expected_intervals"] for case in spec["diagnostics"]])
    result["status"] = "PASS" if ok else "SOURCE_REVIEW_REQUIRED"
    publish(receipt, result)
    require(ok, "Source differences require review. See probe_report.json. No values were substituted.")


def verify_exports(folder, study, expected_units, run_id, universe=None):
    """Check each base and extended CSV, all unit-month keys and national totals."""
    import pandas as pd
    import numpy as np

    files = list(folder.rglob("*.csv"))
    report = {}
    used = set()
    mapping = {}
    identity = ["level", "unit_id", "unit_code", "parent_id", "parent_code"]
    def signatures(frame):
        return set(frame[identity].fillna("").astype(str).itertuples(index=False, name=None))
    if universe is not None:
        units = pd.read_csv(universe, dtype=str)
        for level, count in expected_units.items():
            selected = units[units.level == level]
            require(len(selected) == count and selected.unit_id.nunique() == count, "Invalid unit universe")
            mapping[level] = signatures(selected)
    for sensor in ("modis", "viirs"):
        start = study["start_yyyymm"]
        if sensor == "viirs":
            start = max(start, study["viirs_support_start_yyyymm"])
        months = [int(t.strftime("%Y%m")) for t in pd.period_range(str(start), str(study["end_yyyymm"]), freq="M")]
        headers = {kind: read(ROOT / "RP1_Project/rp1_mv_firms_panels/configs/schemas" /
                              f"rp1_af_monthly_{kind}_{sensor}.schema.json")["required"]
                   for kind in ("base", "ext")}
        totals = {}
        report[sensor] = {}
        for level, n in expected_units.items():
            parts = []
            for path in sorted((folder / level / sensor).glob("*.csv")):
                if "_ext_" in path.name:
                    continue
                ext = path.with_name(path.name.replace("_" + level + "_", "_" + level + "_ext_", 1))
                require(ext != path and ext.exists(), "Missing extended export for " + path.name)
                base, extra = [pd.read_csv(f, dtype={"unit_id": str}, low_memory=False) for f in (path, ext)]
                require(list(base.columns) == headers["base"] and list(extra.columns) == headers["ext"],
                        "Unexpected export schema or field order")
                require(extra[sensor + "_in_coverage_flag"].eq(True).all()
                        and extra[sensor + "_structural_missing_flag"].eq(False).all(),
                        "Export outside sensor support")
                pd.testing.assert_frame_equal(base, extra[base.columns], check_exact=True)
                require(set(base["level"]) == {level} and set(base.run_id) == {run_id}
                        and set(base.schema_version) == {"rp1_af_monthly_v1"}, "Export identity mismatch")
                code = path.stem.rsplit("_", 1)[-1]
                codes = base.unit_code if level == "acz" else base.parent_code
                require(codes.eq(code).all() and (level != "acz" or base.unit_id.nunique() == 1),
                        "Zone code or zone identity mismatch")
                parts.append(base)
                used.update([path, ext])
            require(len(parts) == expected_units["acz"], "Incomplete zone export set")
            frame = pd.concat(parts, ignore_index=True)
            require(frame.unit_id.notna().all() and frame.unit_id.nunique() == n
                    and set(frame.yyyymm) == set(months) and len(frame) == n * len(months)
                    and not frame.duplicated(["unit_id", "yyyymm"]).any(), "Incomplete or duplicate panel keys")
            observed = signatures(frame)
            require(len(observed) == n and observed == mapping.setdefault(level, observed),
                    "Reporting units or zone assignments changed")
            calendar = pd.to_datetime(frame.yyyymm, format="%Y%m", errors="raise").dt
            require((calendar.month == frame.month).all() and (calendar.year == frame.year).all(),
                    "Incorrect calendar fields")
            counts = frame[[sensor + "_det_" + suffix for suffix in ("low", "nominal", "high", "all", "nh")]]
            require(((counts >= 0) & (counts % 1 == 0)).all().all(), "Invalid detection counts")
            count = frame[sensor + "_det_nh"]
            require((count + frame[sensor + "_det_low"] == frame[sensor + "_det_all"]).all(),
                    "All-confidence total mismatch")
            all_counts = frame[sensor + "_det_all"]
            high = frame[sensor + "_det_high"]
            expected_pct = (100.0 * high / all_counts.where(all_counts > 0)).round(3)
            require(np.allclose(frame[sensor + "_pct_high_conf"], expected_pct, rtol=0, atol=1e-9,
                                equal_nan=True), "High-confidence percentage or support mismatch")
            active = frame[sensor + "_days_active_nh"]
            streak = frame[sensor + "_streak_max_nh"]
            require(((active >= 0) & (active % 1 == 0) & (active <= calendar.days_in_month)
                     & (active <= count) & (streak >= 0) & (streak % 1 == 0) & (streak <= active)
                     & ((active == 0) == (count == 0)) & ((streak == 0) == (active == 0))).all(),
                    "Invalid detection support or persistence")
            days, sums, means, p95 = (frame[sensor + "_frp_" + suffix] for suffix in
                                      ("active_days", "sum_daily_max_mw", "mean_mw", "p95_daily_max_mw"))
            require(((count >= 0) & (count % 1 == 0) & (days >= 0) & (days % 1 == 0)
                     & (days <= calendar.days_in_month) & (sums >= 0) & np.isfinite(sums)).all(), "Invalid count or FRP support")
            require((count == frame[sensor + "_det_nominal"] + frame[sensor + "_det_high"]).all(),
                    "Confidence counts fail to reconcile")
            require((means.isna() == (days == 0)).all() and (p95.isna() == (days == 0)).all()
                    and (sums[days == 0] == 0).all()
                    and ((days == 0) | (np.isfinite(p95) & (p95 >= 0) & (p95 <= sums + 1e-8))).all()
                    and np.allclose(means * days, sums.where(days > 0), equal_nan=True, atol=1e-6, rtol=1e-6),
                    "Inconsistent FRP values or denominator")
            totals[level] = count.groupby(frame.yyyymm).sum()
            report[sensor][level] = {"rows": len(frame), "detections_nh": int(count.sum()),
                                      "monthly_nh": {str(m): int(v) for m, v in totals[level].items()}}
        require(totals["district"].equals(totals["acz"]), "Monthly national totals differ by reporting level")
    require(used == set(files), "Unexpected CSV set")
    return {"sensors": report, "files": {f.relative_to(folder).as_posix(): archive.sha(f) for f in sorted(used)}}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("preview", "probe", "pilot", "verify"), nargs="?", default="preview")
    cli.add_argument("--config", default="configs/firms_qualification.json")
    cli.add_argument("--run-id", default="area2024")
    cli.add_argument("--prompt-key", action="store_true", help="Read the MAP_KEY locally with hidden input")
    args = cli.parse_args()
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}", args.run_id), "Invalid run ID")
    spec = read(local(args.config))
    require(spec["schema"] == "obj1-firms-qualification-v1", "Unknown qualification contract")
    workflow = read(local(spec["workflow"]))
    control = read(local(spec["control_workflow"]))
    study = workflow["study"]
    state = local(workflow["output_root"]) / args.run_id
    source = workflow["firms_archive"]["producer_config"]
    require(control["firms_archive"] == workflow["firms_archive"] and workflow["firms_archive"]["mode"] == "build",
            "Inconsistent producer settings")
    require(study["start_yyyymm"] // 100 == study["end_yyyymm"] // 100 and
            study["start_yyyymm"] % 100 == 1 and study["end_yyyymm"] % 100 == 12,
            "Pilot requires a single whole year")
    api = archive.archive_api(ROOT)
    plans = {}
    for name, cfg in (("pilot", workflow), ("control", control)):
        archive.settings(ROOT, cfg)
        conf = api.load_config(local(source), start=cfg["study"]["start_yyyymm"] // 100,
                               end=cfg["study"]["end_yyyymm"] // 100, run_id=args.run_id)
        plans[name] = api.preview(conf)
    if args.action == "preview":
        print(json.dumps(plans, indent=2))
        return
    def stage(step):
        subprocess.run([sys.executable, "-B", str(ROOT / "tools/run_workflow.py"), "--config", spec["workflow"],
                        "--run-id", args.run_id, step], check=True, cwd=ROOT)

    if args.action in ("probe", "pilot"):
        if args.prompt_key:
            require(sys.stdin.isatty(), "Hidden entry requires an interactive local terminal")
            value = getpass("NASA FIRMS MAP_KEY (hidden): ").strip()
            require(re.fullmatch("[A-Za-z0-9_-]{10,200}", value), "Invalid MAP_KEY format")
            os.environ["FIRMS_MAP_KEY"] = value
            del value
        try:
            probes(api, conf, spec, state)
            if args.action == "probe":
                return
            if not (state / "geo.json").exists():
                key = os.environ.pop("FIRMS_MAP_KEY", None)
                stage("geo-reuse" if (ROOT / "RP1_Project/geo_handoff_manifest.json").exists() else "geo")
                if key:
                    os.environ["FIRMS_MAP_KEY"] = key
                    del key
            for step in ("archive-plan", "archive", "archive-admit"):
                stage(step)
        finally:
            os.environ.pop("FIRMS_MAP_KEY", None)
        if not (state / "firms.json").exists():
            stage("firms")
    server = read(state / "firms.json")
    require(server["config_sha256"] == archive.sha(local(server["config_path"])) and
            server["archive_admission_sha256"] == archive.sha(state / "archive_admission.json") and
            server["geo_receipt_sha256"] == archive.sha(state / "geo.json"), "Panel receipt mismatch")
    archive.verify_admission(ROOT, state, workflow, args.run_id, server["geo_receipt_sha256"])
    universe = local("RP1_Project/rp1_mv_firms_panels/data/metadata/unit_universe.csv")
    result = verify_exports(local(server["af_root"]), study, spec["expected_units"], args.run_id, universe)
    result.update(schema="obj1-firms-export-verification-v1", run_id=args.run_id,
                  verified_utc=datetime.now(timezone.utc).isoformat(), status="PASS",
                  config_sha256=archive.sha(local(args.config)), workflow_sha256=archive.sha(local(spec["workflow"])))
    previous = state / "export_verification.json"
    if previous.exists():
        require(read(previous)["files"] == result["files"], "Exports changed after verification")
    publish(previous, result)
    print("FIRMS exports verified", previous)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, AssertionError, RuntimeError, subprocess.CalledProcessError) as exc:
        print("FIRMS qualification stopped.", exc, file=sys.stderr)
        raise SystemExit(1)
