from __future__ import annotations

import copy
import hashlib
import shutil
from pathlib import Path

import pytest
import yaml
from rp1_analysis_v1.config import (
    ConfigurationError,
    load_configuration_bundle,
    load_execution_contract,
)
from rp1_analysis_v1.execution_contract import (
    ExecutionContractError,
    optional_artifact_filenames,
    required_artifact_filenames,
    resolve_execution_mode,
    validate_execution_record,
    validate_required_artifact_presence,
    validate_secondary_completion_state,
)

SUBPROJECT = Path(__file__).resolve().parents[1]
CONFIG = SUBPROJECT / "config"


def _copy_project_config(tmp_path: Path) -> Path:
    root = tmp_path / "project"
    root.mkdir(parents=True)
    shutil.copytree(CONFIG, root / "config")
    shutil.copy2(SUBPROJECT / "pyproject.toml", root / "pyproject.toml")
    return root / "config"


def _mutate(path: Path, mutate) -> None:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    mutate(raw)
    path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")


def _controlled_record(**updates):
    record = {
        "schema": "rp1-notebook-execution-v1",
        "status": "PASS",
        "run_id": "example_run",
        "execution_mode": "controlled_nbclient",
        "canonical_notebook": "ghana_fire_dynamics_analysis.ipynb",
        "package_version": "1.0.0",
        "analysis_schema_version": "rp1-analysis-v1",
        "data_schema_version": "rp1-data-schema-v1",
        "configuration_sha256": "c" * 64,
        "operational_configuration_sha256": "e" * 64,
        "final_section_reached": True,
        "canonical_gate_status": "PASS",
        "canonical_gate_sha256": "d" * 64,
        "reproducibility_manifest_sha256": "b" * 64,
        "publication_gate_status": "PASS",
        "section_gates": {
            "scaffold": "PASS",
            "rq1": "PASS",
            "rq2": "PASS",
            "rq3": "PASS",
            "secondary": "PASS",
        },
        "input_validation_status": "PASS",
        "canonical_input_identity": "MATCH",
        "secondary_execution_state": "RESULTS_VALIDATED",
        "secondary_integration_state": "INTEGRATED",
        "secondary_validated_model_count": 2,
        "satscan_execution_performed": False,
        "notebook_snapshot_required": True,
        "notebook_snapshot_available": True,
        "completion_timestamp_utc": "2026-09-10T10:00:00Z",
        "kernel_name": "python3",
        "execution_cwd_policy": "isolated_temporary_directory",
        "code_cells": 18,
        "executed_code_cells": 18,
        "executed_notebook_sha256": "a" * 64,
    }
    record.update(updates)
    return record


def _interactive_record(**updates):
    record = {
        "schema": "rp1-notebook-execution-v1",
        "status": "PASS",
        "run_id": "example_run",
        "execution_mode": "interactive_jupyter",
        "canonical_notebook": "ghana_fire_dynamics_analysis.ipynb",
        "final_section_reached": True,
        "canonical_gate_status": "PASS",
        "reproducibility_manifest_sha256": "b" * 64,
        "configuration_sha256": "c" * 64,
        "secondary_execution_state": "RESULTS_VALIDATED",
        "secondary_integration_state": "INTEGRATED",
        "completion_timestamp_utc": "2026-09-10T10:00:00Z",
        "canonical_gate_sha256": "d" * 64,
        "operational_configuration_sha256": "e" * 64,
        "package_version": "1.0.0",
        "analysis_schema_version": "rp1-analysis-v1",
        "data_schema_version": "rp1-data-schema-v1",
        "publication_gate_status": "PASS",
        "section_gates": {"scaffold": "PASS", "rq1": "PASS", "rq2": "PASS", "rq3": "PASS", "secondary": "PASS"},
        "input_validation_status": "PASS",
        "canonical_input_identity": "MATCH",
        "secondary_validated_model_count": 2,
        "satscan_execution_performed": False,
        "notebook_snapshot_required": False,
        "notebook_snapshot_available": False,
        "provenance_limitations": ["interactive frontend save state not attested"],
    }
    record.update(updates)
    return record


def test_execution_contract_loads_as_separate_operational_authority() -> None:
    bundle = load_configuration_bundle(CONFIG)
    contract = bundle.execution
    assert contract.schema_version == "rp1-execution-contract-v1"
    assert contract.contract_id == "rp1-run-completion-v1"
    assert contract.execution_record_schema == "rp1-notebook-execution-v1"
    assert set(contract.modes) == {"controlled_nbclient", "interactive_jupyter"}
    assert set(bundle.file_hashes) == {
        "analysis_contract.yml",
        "data_schema_contract.yml",
        "method_authorities.yml",
        "output_contract.yml",
        "figure_contract.yml",
    }
    assert set(bundle.operational_file_hashes) == {"execution_contract.yml"}
    assert len(bundle.configuration_sha256) == 64
    assert len(bundle.operational_configuration_sha256) == 64


def test_execution_contract_is_recorded_separately_in_realised_configuration() -> None:
    realised = load_configuration_bundle(CONFIG).realised_dict()
    assert set(realised["operational_config_file_sha256"]) == {"execution_contract.yml"}
    assert realised["operational_contracts"]["execution_contract.yml"]["contract_id"] == "rp1-run-completion-v1"
    assert "execution_contract.yml" not in realised["config_file_sha256"]
    assert "execution_contract.yml" not in realised["contracts"]


def test_operational_mutation_changes_only_operational_hash(tmp_path: Path) -> None:
    original = load_configuration_bundle(CONFIG)
    config = _copy_project_config(tmp_path)
    _mutate(
        config / "execution_contract.yml",
        lambda raw: raw["modes"]["interactive_jupyter"]["optional_artifact_roles"].clear(),
    )
    # Clearing the sole optional role is a semantically valid operational mutation.
    mutated = load_configuration_bundle(config)
    assert mutated.configuration_sha256 == original.configuration_sha256
    assert mutated.file_hashes == original.file_hashes
    assert mutated.operational_configuration_sha256 != original.operational_configuration_sha256


def test_mode_artifact_requirements_are_explicit() -> None:
    contract = load_execution_contract(CONFIG / "execution_contract.yml")
    assert required_artifact_filenames(contract, "controlled_nbclient") == (
        "M_CANONICAL_EXECUTION_GATE.json",
        "M_REPRODUCIBILITY_MANIFEST.json",
        "M_NOTEBOOK_EXECUTION.json",
        "ghana_fire_dynamics_analysis.executed.ipynb",
    )
    assert required_artifact_filenames(contract, "interactive_jupyter") == (
        "M_CANONICAL_EXECUTION_GATE.json",
        "M_REPRODUCIBILITY_MANIFEST.json",
        "M_NOTEBOOK_EXECUTION.json",
    )
    assert optional_artifact_filenames(contract, "interactive_jupyter") == (
        "ghana_fire_dynamics_analysis.executed.ipynb",
    )


def test_missing_and_unknown_execution_modes_fail_closed() -> None:
    contract = load_execution_contract(CONFIG / "execution_contract.yml")
    with pytest.raises(ExecutionContractError, match="missing execution_mode"):
        resolve_execution_mode(contract, {"status": "PASS"})
    with pytest.raises(ExecutionContractError, match="Unsupported execution mode"):
        resolve_execution_mode(contract, {"execution_mode": "invented_mode"})



def test_execution_record_schema_mismatch_fails_closed() -> None:
    contract = load_execution_contract(CONFIG / "execution_contract.yml")
    with pytest.raises(ExecutionContractError, match="record schema"):
        validate_execution_record(_controlled_record(schema="unsupported-execution-schema"), contract)


def test_controlled_mode_preserves_strict_code_cell_and_snapshot_evidence() -> None:
    contract = load_execution_contract(CONFIG / "execution_contract.yml")
    mode = validate_execution_record(_controlled_record(), contract, expected_run_id="example_run")
    assert mode.mode_id == "controlled_nbclient"
    with pytest.raises(ExecutionContractError, match="incomplete code-cell execution"):
        validate_execution_record(_controlled_record(executed_code_cells=17), contract)
    with pytest.raises(ExecutionContractError, match="executed_notebook_sha256"):
        validate_execution_record(_controlled_record(executed_notebook_sha256="bad"), contract)


def test_controlled_mode_accepts_valid_noncanonical_input_identity() -> None:
    contract = load_execution_contract(CONFIG / "execution_contract.yml")
    mode = validate_execution_record(
        _controlled_record(canonical_input_identity="DIFFERENT"),
        contract,
        expected_run_id="example_run",
    )
    assert mode.mode_id == "controlled_nbclient"


def test_interactive_mode_does_not_claim_wrapper_code_cell_or_snapshot_requirement() -> None:
    contract = load_execution_contract(CONFIG / "execution_contract.yml")
    mode = validate_execution_record(_interactive_record(), contract, expected_run_id="example_run")
    assert mode.mode_id == "interactive_jupyter"
    assert mode.notebook_snapshot_required is False
    assert mode.notebook_snapshot_sha256_required is False
    assert mode.code_cell_completion_rule == "not_required"
    assert "executed_notebook" not in mode.required_artifact_roles


def test_execution_record_missing_required_field_fails_closed() -> None:
    contract = load_execution_contract(CONFIG / "execution_contract.yml")
    record = _interactive_record()
    del record["reproducibility_manifest_sha256"]
    with pytest.raises(ExecutionContractError, match="missing required field"):
        validate_execution_record(record, contract)


def test_execution_record_run_identity_and_status_fail_closed() -> None:
    contract = load_execution_contract(CONFIG / "execution_contract.yml")
    with pytest.raises(ExecutionContractError, match="run_id mismatch"):
        validate_execution_record(_controlled_record(), contract, expected_run_id="other")
    with pytest.raises(ExecutionContractError, match="status must be PASS"):
        validate_execution_record(_controlled_record(status="FAIL"), contract)


def test_interactive_results_validated_requires_integrated_secondary_state() -> None:
    contract = load_execution_contract(CONFIG / "execution_contract.yml")
    with pytest.raises(ExecutionContractError, match="requires secondary integration state INTEGRATED"):
        validate_execution_record(_interactive_record(secondary_integration_state="NOT_INTEGRATED"), contract)
    with pytest.raises(ExecutionContractError, match="Unsupported secondary completion state"):
        validate_execution_record(_interactive_record(secondary_execution_state="INPUTS_READY"), contract)


def test_interactive_external_results_required_is_legitimate_without_integrated_state() -> None:
    contract = load_execution_contract(CONFIG / "execution_contract.yml")
    record = _interactive_record(
        secondary_execution_state="EXTERNAL_RESULTS_REQUIRED",
        secondary_integration_state="NOT_INTEGRATED",
        secondary_validated_model_count=0,
    )
    assert validate_execution_record(record, contract).mode_id == "interactive_jupyter"


def test_interactive_final_section_gate_hashes_and_timestamp_are_fail_closed() -> None:
    contract = load_execution_contract(CONFIG / "execution_contract.yml")
    with pytest.raises(ExecutionContractError, match="final_section_reached=true"):
        validate_execution_record(_interactive_record(final_section_reached=False), contract)
    with pytest.raises(ExecutionContractError, match="canonical_gate_status=PASS"):
        validate_execution_record(_interactive_record(canonical_gate_status="FAIL"), contract)
    with pytest.raises(ExecutionContractError, match="configuration_sha256"):
        validate_execution_record(_interactive_record(configuration_sha256="bad"), contract)
    with pytest.raises(ExecutionContractError, match="UTC Z-suffixed"):
        validate_execution_record(_interactive_record(completion_timestamp_utc="2026-09-10"), contract)


def test_mode_specific_artifact_presence_is_enforced(tmp_path: Path) -> None:
    contract = load_execution_contract(CONFIG / "execution_contract.yml")
    for name in required_artifact_filenames(contract, "interactive_jupyter"):
        (tmp_path / name).write_text("x", encoding="utf-8")
    validate_required_artifact_presence(contract, "interactive_jupyter", tmp_path)
    with pytest.raises(ExecutionContractError, match="ghana_fire_dynamics_analysis.executed.ipynb"):
        validate_required_artifact_presence(contract, "controlled_nbclient", tmp_path)


def test_execution_contract_rejects_unknown_mode_configuration(tmp_path: Path) -> None:
    config = _copy_project_config(tmp_path)
    _mutate(
        config / "execution_contract.yml",
        lambda raw: raw["modes"].__setitem__("invented", copy.deepcopy(raw["modes"]["interactive_jupyter"])),
    )
    with pytest.raises(ConfigurationError, match="modes must contain exactly"):
        load_execution_contract(config / "execution_contract.yml")


def test_execution_contract_rejects_missing_mode_and_weakened_automated_evidence(tmp_path: Path) -> None:
    config = _copy_project_config(tmp_path)
    _mutate(config / "execution_contract.yml", lambda raw: raw["modes"].pop("interactive_jupyter"))
    with pytest.raises(ConfigurationError, match="modes must contain exactly"):
        load_execution_contract(config / "execution_contract.yml")

    config = _copy_project_config(tmp_path / "second")
    _mutate(
        config / "execution_contract.yml",
        lambda raw: raw["modes"]["controlled_nbclient"].__setitem__("notebook_snapshot_required", False),
    )
    with pytest.raises(ConfigurationError, match="controlled_nbclient must require"):
        load_execution_contract(config / "execution_contract.yml")


def test_execution_contract_rejects_interactive_snapshot_requirement(tmp_path: Path) -> None:
    config = _copy_project_config(tmp_path)
    _mutate(
        config / "execution_contract.yml",
        lambda raw: raw["modes"]["interactive_jupyter"].__setitem__("notebook_snapshot_required", True),
    )
    with pytest.raises(ConfigurationError, match="interactive_jupyter must not require"):
        load_execution_contract(config / "execution_contract.yml")


def test_execution_contract_rejects_non_fail_closed_policy(tmp_path: Path) -> None:
    config = _copy_project_config(tmp_path)
    _mutate(
        config / "execution_contract.yml",
        lambda raw: raw["validation"].__setitem__("unknown_mode_policy", "fallback"),
    )
    with pytest.raises(ConfigurationError, match="must be fail_closed"):
        load_execution_contract(config / "execution_contract.yml")


def test_scientific_contract_hashes_are_independent_of_execution_contract(tmp_path: Path) -> None:
    bundle = load_configuration_bundle(CONFIG)
    expected = {name: hashlib.sha256((CONFIG / name).read_bytes()).hexdigest()
                for name in bundle.file_hashes}
    assert dict(bundle.file_hashes) == expected
    expected_digest = hashlib.sha256(
        __import__("json").dumps(dict(sorted(expected.items())), separators=(",", ":"), sort_keys=True).encode()
    ).hexdigest()
    assert bundle.configuration_sha256 == expected_digest
    copied = _copy_project_config(tmp_path)
    execution_path = copied / "execution_contract.yml"
    execution_path.write_text(execution_path.read_text(encoding="utf-8") + "\n# local test\n", encoding="utf-8")
    changed = load_configuration_bundle(copied)
    assert changed.configuration_sha256 == bundle.configuration_sha256
    assert changed.operational_file_hashes["execution_contract.yml"] != bundle.operational_file_hashes["execution_contract.yml"]


def test_secondary_completion_state_is_contract_driven() -> None:
    contract = load_execution_contract(CONFIG / "execution_contract.yml")
    assert validate_secondary_completion_state(contract, "EXTERNAL_RESULTS_REQUIRED") == "EXTERNAL_RESULTS_REQUIRED"
    assert validate_secondary_completion_state(contract, "RESULTS_VALIDATED") == "RESULTS_VALIDATED"
    with pytest.raises(ExecutionContractError, match="Unsupported secondary completion state"):
        validate_secondary_completion_state(contract, "INPUTS_READY")


def test_results_validated_state_can_require_integrated_evidence_when_available() -> None:
    contract = load_execution_contract(CONFIG / "execution_contract.yml")
    assert (
        validate_secondary_completion_state(
            contract,
            "RESULTS_VALIDATED",
            integration_state="INTEGRATED",
            require_integrated_if_validated=True,
        )
        == "RESULTS_VALIDATED"
    )
    with pytest.raises(ExecutionContractError, match="requires secondary integration state INTEGRATED"):
        validate_secondary_completion_state(
            contract,
            "RESULTS_VALIDATED",
            integration_state="NOT_INTEGRATED",
            require_integrated_if_validated=True,
        )


def test_interactive_completion_requires_honest_extended_provenance_fields() -> None:
    contract = load_execution_contract(CONFIG / "execution_contract.yml")
    with pytest.raises(ExecutionContractError, match="publication_gate_status=PASS"):
        validate_execution_record(_interactive_record(publication_gate_status="FAIL"), contract)
    with pytest.raises(ExecutionContractError, match="every section gate to PASS"):
        validate_execution_record(_interactive_record(section_gates={"rq1": "FAIL"}), contract)
    with pytest.raises(ExecutionContractError, match="satscan_execution_performed=false"):
        validate_execution_record(_interactive_record(satscan_execution_performed=True), contract)
    with pytest.raises(ExecutionContractError, match="provenance_limitations"):
        validate_execution_record(_interactive_record(provenance_limitations=[]), contract)
    with pytest.raises(ExecutionContractError, match="positive validated model count"):
        validate_execution_record(_interactive_record(secondary_validated_model_count=0), contract)


@pytest.mark.parametrize("identity", ["MATCH", "DIFFERENT"])
def test_execution_record_rejects_failed_input_validation_for_any_identity(identity: str) -> None:
    contract = load_execution_contract(CONFIG / "execution_contract.yml")
    with pytest.raises(ExecutionContractError, match="input_validation_status=PASS"):
        validate_execution_record(
            _controlled_record(
                input_validation_status="FAIL",
                canonical_input_identity=identity,
            ),
            contract,
        )


@pytest.mark.parametrize("record_factory", [_controlled_record, _interactive_record])
def test_scan_evidence_count_contract_for_both_execution_modes(record_factory):
    from rp1_analysis_v1.execution_contract import scan_validation_summary

    contract = load_execution_contract(CONFIG / "execution_contract.yml")
    outcomes = {
        model: {"state": "RESULTS_VALIDATED", "significant_clusters": count, "evidence": evidence}
        for model, count, evidence in (
            ("MCD64A1_POISSON_PRIMARY", 1, "RESULT_FILES_ONLY"),
            ("VIIRS_STP_PRIMARY", 2, "RECEIPT"),
            ("MCD64A1_POISSON_GT50", 0, "RECEIPT"),
        )
    }
    record = record_factory(**scan_validation_summary(outcomes, primary_count=2))
    assert validate_execution_record(record, contract).mode_id == record["execution_mode"]
    for name, invalid in (
        ("primary_validated_model_count", 3), ("restricted_validated_model_count", True),
        ("total_validated_model_count", 2), ("scan_outcomes", None),
        ("secondary_validated_model_count", 3),
    ):
        with pytest.raises(ExecutionContractError, match="SaTScan"):
            validate_execution_record({**record, name: invalid}, contract)
    with pytest.raises(ExecutionContractError, match="SaTScan"):
        scan_validation_summary(outcomes, primary_count=0)


@pytest.mark.parametrize(
    "state, expected",
    [("RESULTS_VALIDATED", (2, 0, 2)), ("EXTERNAL_RESULTS_REQUIRED", (0, 0, 0)), ("FAIL", (None, None, None))],
)
def test_validation_report_does_not_imply_missing_or_failed_scans_were_validated(
    tmp_path, monkeypatch, state, expected,
):
    from types import SimpleNamespace

    from rp1_analysis_v1 import operations
    from rp1_analysis_v1.execution_contract import SCAN_COUNT_FIELDS
    from rp1_analysis_v1.paths import ProjectPaths

    paths = ProjectPaths(tmp_path)
    run_id = "partial_scan"
    registry = tmp_path / f"out/runs/{run_id}_pub/90_integrated/T_TABLE_REGISTRY.csv"
    registry.parent.mkdir(parents=True)
    registry.touch()
    availability = {"tables": {"available": 0}, "figures": {"available": 0}}

    def validate(**kwargs):
        if state == "FAIL":
            raise operations.IntegrationError("Invalid scan evidence")
        return SimpleNamespace(
            status="INCOMPLETE", run_id=run_id, secondary_external_state=state,
            publication_files=0, secondary_files=0, closeout_files=0, publication_tables=0,
            publication_figures=0, output_inventory=[],
            checks=({"check": "publication_availability", "observed": availability},),
        )

    monkeypatch.setattr(operations, "load_configuration_bundle", lambda _: load_configuration_bundle(CONFIG))
    monkeypatch.setattr(operations, "validate_run_authority", validate)
    monkeypatch.setattr(operations, "publication_availability", lambda *_: availability)
    report = operations.validate_run_report(paths=paths, run_id=run_id, allow_partial=True)
    assert report["status"] == ("FAIL" if state == "FAIL" else "INCOMPLETE")
    assert report["study_complete"] is False
    assert tuple(report[name] for name in SCAN_COUNT_FIELDS) == expected
    assert report["scan_outcomes"] == {}
