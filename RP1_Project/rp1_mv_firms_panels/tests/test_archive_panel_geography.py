"""The geography reconciliation describes the trace without changing panel values."""

import json

import pandas as pd
import pytest
import test_archive_sp_combine_evidence as fixtures
from mv_firms_panels.cli.commands import (
    _ReuseEvidenceError,
    _validate_combine_skip_existing_contract,
)
from mv_firms_panels.core.hashing import sha256_file
from mv_firms_panels.stages.archive_geography import CROSSWALK, SUMMARY, reconcile
from mv_firms_panels.stages.combine_panels import combine_panels


def test_geography_distinct_observations_reuse_and_unchanged_panels(tmp_path):
    kwargs, _ = fixtures._case(tmp_path)
    expected = combine_panels(**kwargs, write_outputs=False)
    result = combine_panels(**kwargs)
    pd.testing.assert_frame_equal(result.panel_monthly, expected.panel_monthly)
    qa = result.manifest_path.parent
    summary = json.loads((qa / SUMMARY).read_text())
    assert summary["status"] == "REVIEW"
    assert summary["assignment_authority"] == "panel_reporting_polygons"
    assert summary["crosswalk"] == {"file": CROSSWALK, "sha256": sha256_file(qa / CROSSWALK), "rows": 4}
    totals = summary["totals"]
    assert totals["trace_rows"] == 10
    assert totals["observations"] == totals["district_different"] == totals["acz_different"] == 4
    assert totals["count_observations"] == 4 and totals["viirs_frp_observations"] == 1
    ledger = pd.read_csv(qa / CROSSWALK)
    assert not ledger.duplicated(["sensor", "year", "obs_id"]).any()
    assert ledger["archive_district"].eq("source district").all()
    assert ledger["panel_district"].eq("D1").all()
    assert ledger["panel_acz"].eq("Z1").all()
    assert ledger["panel_district_boundary_distance_m"].gt(0).all()
    assert ledger["count_trace"].sum() == 4 and ledger["viirs_frp_trace"].sum() == 1

    reuse = dict(repo_root=tmp_path, manifest_path=result.manifest_path, cfg=kwargs["cfg"])
    _validate_combine_skip_existing_contract(**reuse)
    for name in (CROSSWALK, SUMMARY):
        original = (qa / name).read_bytes()
        (qa / name).write_bytes(original + b"\n")
        with pytest.raises(_ReuseEvidenceError, match="evidence changed"):
            _validate_combine_skip_existing_contract(**reuse)
        (qa / name).write_bytes(original)
    manifest = json.loads(result.manifest_path.read_text())
    method = manifest["active_fire_method"]
    method["source_preparation_evidence"] = [
        e for e in method["source_preparation_evidence"] if not e["path"].endswith(SUMMARY)
    ]
    result.manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(_ReuseEvidenceError, match="missing Archive geography"):
        _validate_combine_skip_existing_contract(**reuse)


def test_agreement_and_zone_only_exception(tmp_path, monkeypatch):
    original = fixtures.records

    def points(sensor):
        df = original(sensor)
        df["district"] = "D1"
        df["zone"] = "Z1"
        if sensor == "viirs":
            df.loc[0, "zone"] = "Z2"
            df.loc[1, "district"] = None
        return df

    monkeypatch.setattr(fixtures, "records", points)
    kwargs, _ = fixtures._case(tmp_path)
    qa = combine_panels(**kwargs).manifest_path.parent
    ledger = pd.read_csv(qa / CROSSWALK)
    assert ledger["sensor"].tolist() == ["viirs", "viirs"]
    assert ledger["district_status"].tolist() == ["match", "missing_archive"]
    assert ledger["acz_status"].tolist() == ["different", "match"]
    summary = json.loads((qa / SUMMARY).read_text())
    assert summary["totals"]["district_different"] == 0
    assert summary["totals"]["district_missing_archive"] == 1
    assert summary["totals"]["acz_different"] == 1
    assert summary["annual"][0]["counts"]["exceptions"] == 0


def test_reconciliation_fails_on_invalid_observation_links(tmp_path):
    kwargs, _ = fixtures._case(tmp_path)
    qa = tmp_path / "out/runs/sp/qa"
    prep = json.loads((qa / "prepare_year_viirs_2024_summary.json").read_text())
    receipt = json.loads((qa / "prepare_year_viirs_2024_manifest.json").read_text())
    path = tmp_path / prep["source_observation_trace_csv"]["path"]
    trace = pd.read_csv(path)
    args = dict(repo_root=tmp_path, output_dir=tmp_path / "reports", run_id="sp",
                polygons=kwargs["cfg"].io.inputs.polygons, partitions=[(prep, receipt)])
    for column, value, message in [
        ("obs_id", "unknown", "unknown Archive ID"),
        ("obs_id", trace.at[1, "obs_id"], "Duplicate observation"),
        ("unit_id", "unknown", "Unknown panel unit"),
        ("run_id", "wrong", "wrong source"),
        ("dedup_key", "wrong", "Archive measurement"),
        ("stream", "wrong", "Trace coverage"),
    ]:
        changed = trace.copy()
        changed.at[0, column] = value
        changed.to_csv(path, index=False)
        with pytest.raises(ValueError, match=message):
            reconcile(**args)
        assert not (args["output_dir"] / SUMMARY).exists()

    trace.to_csv(path, index=False)
    reconcile(**args)
    first = [(args["output_dir"] / name).read_bytes() for name in (CROSSWALK, SUMMARY)]
    trace.iloc[::-1].to_csv(path, index=False)
    reconcile(**args)
    assert first == [(args["output_dir"] / name).read_bytes() for name in (CROSSWALK, SUMMARY)]

    metadata = tmp_path / "geography-manifest.json"
    metadata.write_text(json.dumps({"coordinate_precision_decimal_places": 5}))
    prep["input_profile_evidence"]["source_evidence"].append({
        "path": metadata.name, "role": "producer_geography_provenance", "sha256": sha256_file(metadata),
    })
    reconcile(**args)
    crosswalk = pd.read_csv(args["output_dir"] / CROSSWALK)
    assert crosswalk["archive_boundary_decimal_places"].eq(5).all()
    assert crosswalk["panel_boundary_precision"].eq("native").all()
    metadata.write_text("{}")
    with pytest.raises(ValueError, match="Archive geography metadata changed"):
        reconcile(**args)


def test_agreement_writes_a_header_only_crosswalk(tmp_path, monkeypatch):
    original = fixtures.records

    def points(sensor):
        return original(sensor).assign(district="D1", zone="Z1")

    monkeypatch.setattr(fixtures, "records", points)
    kwargs, _ = fixtures._case(tmp_path)
    qa = combine_panels(**kwargs).manifest_path.parent
    ledger = pd.read_csv(qa / CROSSWALK)
    assert ledger.empty and "obs_id" in ledger.columns
    report = json.loads((qa / SUMMARY).read_text())
    assert report["status"] == "PASS"
    assert report["totals"]["observations"] == 4
    assert report["totals"]["exceptions"] == 0
