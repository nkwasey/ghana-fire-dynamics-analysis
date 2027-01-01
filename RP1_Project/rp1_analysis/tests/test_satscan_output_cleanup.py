"""Exercise synthetic-run cleanup without requiring generated study data."""
from contextlib import nullcontext
from pathlib import Path

import pytest

from satscan_test_outputs import temporary_run_outputs


RUN = "pt_direct_1234567890abcdef"


@pytest.mark.parametrize("interrupted", [False, True])
def test_notebook_family_cleanup_preserves_other_outputs(tmp_path, interrupted):
    out = tmp_path / "out"
    other = out / "publication_sources/pt_direct_abcdef0123456789_pub"
    other.mkdir(parents=True)
    marker = other / "SOURCE_MANIFEST.json"
    marker.write_bytes(b"existing study")
    latest = out / "latest_run"
    latest.write_bytes(b"out/runs/study_close\n")
    family = [out / "runs" / (RUN + s) for s in ("_sec", "_pub", "_close")]
    family.append(out / "publication_sources" / (RUN + "_pub"))
    expected = pytest.raises(RuntimeError, match="simulated") if interrupted else nullcontext()
    with expected, temporary_run_outputs(tmp_path, RUN, notebook=True):
        for path in family:
            path.mkdir(parents=True)
            (path / "test.csv").write_bytes(b"temporary")
        latest.write_text(f"out/runs/{RUN}_close\n", encoding="utf-8")
        if interrupted:
            raise RuntimeError("simulated notebook failure")

    assert all(not path.exists() for path in family)
    assert marker.read_bytes() == b"existing study"
    assert latest.read_bytes() == b"out/runs/study_close\n"


def test_secondary_cleanup_respects_another_run_pointer(tmp_path):
    latest = tmp_path / "out/latest_run"
    target = tmp_path / "out/runs" / RUN
    for current in (RUN, "study"):
        with temporary_run_outputs(tmp_path, RUN):
            target.mkdir(parents=True)
            latest.write_text(f"out/runs/{current}\n", encoding="utf-8")
        assert not target.exists()
        if current == RUN:
            assert not latest.exists()
        else:
            assert latest.read_text(encoding="utf-8") == "out/runs/study\n"


def test_cleanup_rejects_collisions_and_invalid_ids(tmp_path):
    existing = tmp_path / "out/publication_sources" / (RUN + "_pub")
    existing.mkdir(parents=True)
    with pytest.raises(FileExistsError), temporary_run_outputs(tmp_path, RUN, notebook=True):
        pytest.fail("existing output accepted")
    assert existing.is_dir()
    with pytest.raises(ValueError), temporary_run_outputs(tmp_path, "../study"):
        pytest.fail("invalid name accepted")


def test_cleanup_rechecks_redirected_paths_on_exit(tmp_path, monkeypatch):
    target = tmp_path.resolve() / "out/runs" / RUN
    other = tmp_path / "unrelated"
    other.mkdir()
    resolve = Path.resolve
    with pytest.raises(RuntimeError, match="redirected"), temporary_run_outputs(tmp_path, RUN):
        # Simulate a parent link even on hosts that cannot create symlinks.
        target.mkdir(parents=True)
        monkeypatch.setattr(Path, "resolve", lambda p, *a, **k: other if p == target else resolve(p, *a, **k))
    assert target.is_dir() and other.is_dir()
