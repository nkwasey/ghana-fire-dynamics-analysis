"""Exercise companion admission without real study inputs or credentials."""

import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("admit_inputs", ROOT / "tools/admit_analysis_inputs.py")
admission = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(admission)
PANEL = admission.PANEL_MANIFEST.parent / "panel.csv"
RECEIPT = Path("qa/combine.json")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def companion(tmp_path):
    source = tmp_path / "source"
    destination = tmp_path / "destination"
    panel = source / PANEL
    panel.parent.mkdir(parents=True)
    panel.write_bytes(b"id\n12\n")
    original = panel.parent / "original_manifest.json"
    original.write_bytes(b"{}")
    receipt = source / RECEIPT
    receipt.parent.mkdir()
    receipt.write_bytes(b'{"id":1}')
    manifest = source / admission.PANEL_MANIFEST
    manifest.write_text(json.dumps({
        "analysis_handoff": {
            "original_manifest_file": original.name,
            "original_manifest_sha256": digest(original),
        },
        "active_fire_method": {
            "evidence_files": [],
            "viirs_preparation_evidence": [],
            "source_preparation_evidence": [],
            "combine_receipt": {"path": RECEIPT.as_posix(), "sha256": digest(receipt)},
        },
    }), encoding="utf-8")
    (source / admission.INVENTORY).write_text(json.dumps({
        "files": [
            {
                "staged_path": path.relative_to(source / admission.ANALYSIS).as_posix(),
                "sha256": digest(path),
                "size_bytes": path.stat().st_size,
            }
            for path in (manifest, panel)
        ],
    }), encoding="utf-8")
    return source, destination


def test_copy_then_reuse_verifies_every_file(companion):
    source, destination = companion
    files = [p for p in source.rglob("*") if p.is_file()]
    summary = admission.admit(source, destination)
    assert summary == {
        "input_inventory_sha256": digest(source / admission.INVENTORY),
        "count": len(files),
        "copied": len(files),
        "verified_existing": 0,
        "bytes": sum(p.stat().st_size for p in files),
    }
    assert admission.admit(source, destination) == dict(summary, copied=0, verified_existing=len(files))
    for path in files:
        assert (destination / path.relative_to(source)).read_bytes() == path.read_bytes()


@pytest.mark.parametrize("relative", [PANEL, RECEIPT])
def test_reuse_rejects_same_size_source_change_even_without_declared_size(companion, relative):
    source, destination = companion
    admission.admit(source, destination)
    original = (source / relative).read_bytes()
    (source / relative).write_bytes(b"x" * len(original))
    with pytest.raises(ValueError, match="Source hash differs") as exc:
        admission.admit(source, destination)
    assert str(relative) in str(exc.value)
    assert (destination / relative).read_bytes() == original


def test_reuse_rejects_truncated_source(companion):
    source, destination = companion
    admission.admit(source, destination)
    original = (source / PANEL).read_bytes()
    (source / PANEL).write_bytes(original[:-1])
    with pytest.raises(ValueError, match="Source byte count differs"):
        admission.admit(source, destination)
    assert (destination / PANEL).read_bytes() == original


def test_reuse_never_overwrites_a_changed_destination(companion):
    source, destination = companion
    admission.admit(source, destination)
    (destination / PANEL).write_bytes(b"id\n34\n")
    with pytest.raises(ValueError, match="Existing destination differs"):
        admission.admit(source, destination)
    assert (destination / PANEL).read_bytes() == b"id\n34\n"
    assert (source / PANEL).read_bytes() == b"id\n12\n"


def test_bad_copy_is_never_published_and_retry_can_resume(companion, monkeypatch):
    source, destination = companion
    copyfile = admission.shutil.copyfile

    def damaged_copy(original, temporary):
        copyfile(original, temporary)
        if original == source / PANEL:
            temporary.write_bytes(b"id\n34\n")

    with monkeypatch.context() as patch:
        patch.setattr(admission.shutil, "copyfile", damaged_copy)
        with pytest.raises(ValueError, match="Copied source differs"):
            admission.admit(source, destination)
    assert not (destination / PANEL).exists()
    assert not list(destination.rglob(".admit-*"))
    summary = admission.admit(source, destination)
    assert summary["verified_existing"] == 1
    assert summary["copied"] == summary["count"] - 1
    assert (destination / PANEL).read_bytes() == (source / PANEL).read_bytes()


@pytest.mark.parametrize("failure", ["size", "manifest", "conflict", "escape", "missing"])
def test_cli_rejects_inconsistent_companion_and_preserves_existing_data(companion, failure):
    source, destination = companion
    admission.admit(source, destination)
    snapshot = {p: digest(p) for p in destination.rglob("*") if p.is_file()}
    inventory = source / admission.INVENTORY
    if failure == "size":
        (source / PANEL).write_bytes(b"truncated")
    elif failure == "manifest":
        (source / admission.PANEL_MANIFEST).write_bytes(b"{}")
    elif failure == "missing":
        (source / RECEIPT).unlink()
    else:
        data = json.loads(inventory.read_text(encoding="utf-8"))
        extra = dict(data["files"][-1], sha256="f" * 64)
        if failure == "escape":
            extra["staged_path"] = "../outside.csv"
        data["files"].append(extra)
        inventory.write_text(json.dumps(data), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-I", "-B", str(ROOT / "tools/admit_analysis_inputs.py"),
         "--source-root", str(source), "--destination-root", str(destination)],
        text=True, capture_output=True, timeout=30,
    )
    assert result.returncode == 1 and "Input admission failed" in result.stderr
    assert {p: digest(p) for p in destination.rglob("*") if p.is_file()} == snapshot


def test_concurrent_destination_creation_is_never_overwritten(companion, monkeypatch):
    source, destination = companion
    copyfile = admission.shutil.copyfile

    def concurrent_copy(original, temporary):
        copyfile(original, temporary)
        if original == source / PANEL:
            (destination / PANEL).write_bytes(b"concurrent writer")

    monkeypatch.setattr(admission.shutil, "copyfile", concurrent_copy)
    with pytest.raises(FileExistsError):
        admission.admit(source, destination)
    assert (destination / PANEL).read_bytes() == b"concurrent writer"
    assert not list(destination.rglob(".admit-*"))
