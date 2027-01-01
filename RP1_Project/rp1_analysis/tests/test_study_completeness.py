# Verify counts and availability independently.

from hashlib import sha256
from types import SimpleNamespace

import pandas as pd
import pytest

from rp1_analysis_v1.integration import _audit_registries
from rp1_analysis_v1.operations import validation_exit_code


def test_missing_invalid_and_deferred_files_are_not_counted_as_available(tmp_path):
    specs = [
        SimpleNamespace(
            output_id=key, requires_results_validated=key == "S21",
            builder_options={"requires_restricted_scan": key == "S21"},
            required_columns=("unit_id", "rate"),
        )
        for key in ("S2", "S7", "S12", "S21")
    ]
    bundle = SimpleNamespace(output=SimpleNamespace(tables=specs), figure=SimpleNamespace(figures=[]))
    records = []
    for spec in specs:
        key = spec.output_id
        filename = tmp_path / f"{key}.csv"
        payload = b"unit_id,rate\na,1\n"
        if key == "S7":
            payload += b"a,2\n"  # Duplicate ID, correctly recorded hash.
        if key in {"S2", "S7"}:
            filename.write_bytes(payload)
        records.append({
            "table_id": key,
            "availability": "AVAILABLE" if key != "S21" else "RESTRICTED_SCAN_RESULTS_REQUIRED",
            "path": filename.name if key != "S21" else "",
            "size_bytes": len(payload) if key != "S21" else 0,
            "sha256": sha256(payload).hexdigest() if key != "S21" else "",
        })
    results = _audit_registries(tmp_path, bundle, pd.DataFrame(records), pd.DataFrame())["tables"]
    assert results["declared"] == 4
    for group, identifier in [
        ("available", "S2"), ("missing", "S12"), ("invalid", "S7"), ("deferred", "S21"),
    ]:
        assert results[group] == 1
        assert results["ids"][group] == [identifier]
    (tmp_path / "S2.csv").write_bytes(b"unit_id,rate\na,2\n")
    changed = _audit_registries(tmp_path, bundle, pd.DataFrame(records), pd.DataFrame())["tables"]
    assert changed["ids"]["invalid"] == ["S2", "S7"]
    assert changed["available"] == 0


@pytest.mark.parametrize(
    "state,scope,expected",
    [
        ("PASS", "full_study", 0),
        ("INCOMPLETE", "full_study", 1),
        ("INCOMPLETE", "partial_inspection", 0),
        ("FAIL", "partial_inspection", 1),
        ("FAIL", "full_study", 1),
    ],
)
def test_partial_inspection_is_explicit_and_never_hides_invalid_material(state, scope, expected):
    assert validation_exit_code({"status": state, "scope": scope}) == expected

def test_native_run_path_preserves_run_and_model_across_drive_changes(tmp_path):
    from rp1_analysis_v1.satscan_io import ExternalResultValidationError, _check_native_run_path

    suffix = "out/runs/study_sec/04_secondary_concentration/satscan/model/model.cas"
    expected = tmp_path / "relocated project" / suffix
    _check_native_run_path("G:/study/" + suffix, expected, "Case File")
    _check_native_run_path("/mnt/c/new project/" + suffix, expected, "Case File")
    with pytest.raises(ExternalResultValidationError, match="different run"):
        _check_native_run_path("G:/study/" + suffix.replace("study_sec", "other_sec"), expected, "Case File")
    with pytest.raises(ExternalResultValidationError, match="different run"):
        _check_native_run_path("G:/study/" + suffix.replace("/model/", "/other/"), expected, "Case File")
