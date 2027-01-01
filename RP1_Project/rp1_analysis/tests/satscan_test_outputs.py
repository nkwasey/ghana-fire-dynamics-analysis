"""Scoped cleanup for synthetic runs in an analysis checkout."""
from contextlib import contextmanager
import os
from pathlib import Path
import re
import shutil

from rp1_analysis_v1.paths import _atomic_pointer_write


def _require_local(path: Path) -> None:
    if path.is_symlink() or path.is_junction() or path.resolve() != path:
        raise RuntimeError(f"Refusing redirected test output: {path}")


@contextmanager
def temporary_run_outputs(root: Path, *run_ids: str, notebook: bool = False):
    """Reserve fresh test names and remove only their outputs, even on failure."""
    root = root.resolve(strict=True)
    pointer = root / "out/latest_run"
    targets = []
    for run_id in run_ids:
        if not re.fullmatch(r"pt_[a-z0-9_]{1,6}_[0-9a-f]{16}", run_id):
            raise ValueError(f"Expected a generated test run identifier: {run_id}")
        suffixes = ("_sec", "_pub", "_close") if notebook else ("",)
        targets.extend(root / "out/runs" / (run_id + suffix) for suffix in suffixes)
        if notebook:
            targets.append(root / "out/publication_sources" / (run_id + "_pub"))

    _require_local(pointer)
    previous = pointer.read_bytes() if pointer.exists() else None
    for path in targets:
        _require_local(path)
        if os.path.lexists(path):
            raise FileExistsError(f"Test output already exists: {path}")

    try:
        yield
    finally:
        # Leave the pointer alone if another study has since taken its place.
        _require_local(pointer)
        owned = {p.relative_to(root).as_posix() for p in targets if p.parent.name == "runs"}
        if pointer.exists() and pointer.read_text(encoding="utf-8").strip() in owned:
            if previous is None:
                pointer.unlink()
            else:
                _atomic_pointer_write(pointer, previous.decode("utf-8"))
        for path in targets:
            _require_local(path)
            if path.exists():
                shutil.rmtree(path)
