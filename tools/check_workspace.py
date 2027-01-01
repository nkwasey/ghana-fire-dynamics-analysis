"""Exercise temporary file operations used by source builds without importing the project."""
from __future__ import annotations

import argparse
import errno
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def _mount_id(path):
    """Identify the actual mounted filesystem used when this directory is opened."""
    if not hasattr(os, "O_PATH"):
        return None
    try:
        descriptor = os.open(path, os.O_PATH | os.O_DIRECTORY)
        try:
            with open(f"/proc/self/fdinfo/{descriptor}", encoding="ascii") as stream:
                for line in stream:
                    if line.startswith("mnt_id:"):
                        return int(line.partition(":")[2])
        finally:
            os.close(descriptor)
    except (OSError, ValueError):
        pass
    return None


def _linux_mount(path):
    """Report only safe options for the active mount, even with stacked DrvFS mounts."""
    if not shutil.which("findmnt"):
        return {}
    active = _mount_id(path)
    try:
        result = subprocess.run(
            ["findmnt", "--json", "--list", "--target", str(path),
             "--output", "ID,TARGET,FSTYPE,OPTIONS"],
            text=True, capture_output=True, timeout=10,
        )
        if result.returncode != 0:
            return {}
        entries = json.loads(result.stdout)["filesystems"]
        if not isinstance(entries, list) or not all(isinstance(row, dict) for row in entries):
            return {}
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
        # Mount diagnostics are optional. Never skip the actual filesystem tests.
        return {}
    info = {"mount_entries": len(entries)}
    matches = entries if active is None else [
        row for row in entries if str(row.get("id")) == str(active)
    ]
    if len(matches) != 1:
        info["mount_resolution"] = "unresolved"
        return info
    row = matches[0]
    if active is not None:
        info["mount_id"] = active
    # Options can contain credentials. Only report the permitted tokens.
    options = re.split("[,;]", str(row.get("options") or ""))
    info.update(mount=row.get("target"), filesystem=row.get("fstype"), options=list(dict.fromkeys(
        t for t in options
        if t in {"rw", "ro", "metadata", "noexec", "nosuid", "nodev", "aname=drvfs"}
        or re.fullmatch(r"(uid|gid|umask|fmask|dmask)=[0-9]+", t)
    )))
    return info


def filesystem(path):
    info = {"path": str(path), "free_bytes": shutil.disk_usage(path).free}
    if sys.platform == "linux":
        info.update(_linux_mount(path))
    else:
        info["volume"] = path.anchor
    return info


def probe(parent):
    result = {"path": str(parent), "issues": [], "status": "PASS"}
    operation = "inspect"
    folder = None
    try:
        result.update(filesystem(parent))
        operation = "mkdir"
        folder = Path(tempfile.mkdtemp(prefix=".obj1-probe-", dir=parent))
        path = folder / "metadata"
        operation = "create"
        with path.open("xb") as stream:
            operation = "write"
            stream.write(b"obj1")
            stream.flush()
            os.fsync(stream.fileno())
        operation = "read"
        if path.read_bytes() != b"obj1":
            raise OSError(errno.EIO, "readback mismatch")
        operation = "chmod"
        os.chmod(path, 0o644)
        mode = stat.S_IMODE(path.stat().st_mode)
        result["effective_mode"] = oct(mode)
        if os.name == "posix" and mode & 0o444 != 0o444:
            raise OSError(errno.EPERM, "required read permissions not applied")
        # Exercise the same private-file creation pattern as local package builds.
        operation = "temporary-metadata"
        with tempfile.NamedTemporaryFile(dir=folder, delete=False, mode="wb") as handle:
            handle.write(b"package")
            package = Path(handle.name)
        operation = "chmod-metadata"
        os.chmod(package, stat.S_IMODE(package.stat().st_mode) | stat.S_IRGRP | stat.S_IROTH)
        result["metadata_mode"] = oct(stat.S_IMODE(package.stat().st_mode))
        operation = "publish-metadata"
        os.replace(package, folder / "PKG-INFO")
        operation = "rename"
        tmp = path.rename(folder / "staged")
        operation = "lock"
        with path.open("xb"):
            try:
                with path.open("xb"):
                    raise OSError(errno.EIO, "exclusive create did not reject an occupied path")
            except FileExistsError:
                pass
        operation = "replace"
        os.replace(tmp, path)
        if path.read_bytes() != b"obj1":
            raise OSError(errno.EIO, "replacement mismatch")
        operation = "unlink"
        path.unlink()
    except Exception as exc:
        result["issues"].append({"operation": operation, "errno": getattr(exc, "errno", None),
                                 "error": str(exc)})
    finally:
        if folder is not None:
            try:
                shutil.rmtree(folder)
            except OSError as exc:
                result["issues"].append({"operation": "cleanup", "errno": exc.errno,
                                         "error": str(exc), "path": str(folder)})
    if result["issues"]:
        result["status"] = "FAIL"
    return result


def check(paths):
    release = platform.release()
    wsl = sys.platform == "linux" and ("microsoft" in release.lower() or "WSL_DISTRO_NAME" in os.environ)
    checks = [probe(path) for path in dict.fromkeys(paths)]
    return {"schema_version": 1, "platform": "WSL" if wsl else platform.system(),
            "release": release, "python": sys.executable, "checks": checks,
            "status": "PASS" if all(r["status"] == "PASS" for r in checks) else "FAIL"}


def temporary_root():
    # tempfile normally falls back to the current directory if no other location works.
    for key in ("TMPDIR", "TEMP", "TMP"):
        if os.environ.get(key):
            return Path(os.environ[key]).resolve()
    return Path(tempfile.gettempdir()).resolve()


def show(result):
    print(json.dumps(result, indent=2))
    print("WORKSPACE_COMPATIBILITY=" + result["status"])
    if result["status"] != "PASS":
        print("Stop before installation. Check permissions and mount options at the reported path. "
              "See docs/troubleshooting.md for a native-filesystem control.", file=sys.stderr)


def save_report(path, report, root=ROOT):
    if path is None:
        return
    path = path.resolve()
    if path.is_relative_to(root):
        raise ValueError("Choose a new evidence file outside the project.")
    with path.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json-out", type=Path)
    args = parser.parse_args()
    try:
        report = check([ROOT, temporary_root()])
        show(report)
        save_report(args.json_out, report)
        return int(report["status"] != "PASS")
    except (OSError, ValueError) as exc:
        print(f"Workspace check failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
