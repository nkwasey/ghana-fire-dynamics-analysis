"""Offline regression coverage for installation and recovery."""
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]


def tool(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def test_control_check_uses_only_private_scratch(tmp_path):
    checker = tool("check_workspace")
    folder = tmp_path / "spaces here"
    folder.mkdir()
    existing = folder / "metadata"
    existing.write_bytes(b"keep")
    assert checker.probe(folder)["status"] == "PASS"
    assert list(folder.iterdir()) == [existing]
    assert existing.read_bytes() == b"keep"
    with pytest.raises(FileExistsError):
        checker.save_report(existing, {})
    with pytest.raises(ValueError):
        checker.save_report(ROOT / "forbidden.json", {})


@pytest.mark.parametrize("fd_info,expected", [
    ("pos:\t0\nflags:\t012000000\nmnt_id:\t87\nino:\t704\n", 87),
    ("pos:\t0\nmnt_id:\tinvalid\n", None),
    ("pos:\t0\nino:\t704\n", None),
])
def test_kernel_mount_id_and_descriptor_cleanup(tmp_path, monkeypatch, fd_info, expected):
    checker = tool("check_workspace")
    closed = []

    def open_info(path, **kwargs):
        assert path == "/proc/self/fdinfo/19"
        return io.StringIO(fd_info)

    monkeypatch.setattr(checker, "os", SimpleNamespace(
        O_PATH=1, O_DIRECTORY=2, open=lambda path, flags: 19, close=closed.append))
    monkeypatch.setattr(checker, "open", open_info, raising=False)
    assert checker._mount_id(tmp_path) == expected
    assert closed == [19]


@pytest.mark.parametrize("active", [87, None, 91])
def test_stacked_mount_options_never_merge(tmp_path, monkeypatch, active):
    checker = tool("check_workspace")
    entries = [
        {"id": 84, "target": "/mnt/g", "fstype": "9p", "options": "ro,uid=0,nosuid"},
        {"id": "87", "target": "/mnt/g", "fstype": "9p",
         "options": "rw,aname=drvfs;path=G:;metadata;uid=1000;gid=1000;secret=private,rw"},
        {"id": 88, "target": "/mnt/g", "fstype": "9p", "options": "nodev,uid=500"},
    ]

    def findmnt(command, **kwargs):
        assert command[command.index("--target") + 1] == str(tmp_path)
        assert "--json" in command and "--list" in command
        assert "ID,TARGET,FSTYPE,OPTIONS" in command
        return subprocess.CompletedProcess(command, 0, json.dumps({"filesystems": entries}))

    monkeypatch.setattr(checker.shutil, "which", lambda name: "findmnt")
    monkeypatch.setattr(checker.subprocess, "run", findmnt)
    monkeypatch.setattr(checker, "_mount_id", lambda path: active)
    report = checker._linux_mount(tmp_path)
    if active == 87:
        assert report == {"mount_entries": 3, "mount_id": 87, "mount": "/mnt/g",
                          "filesystem": "9p",
                          "options": ["rw", "aname=drvfs", "metadata", "uid=1000", "gid=1000"]}
    else:
        assert report == {"mount_entries": 3, "mount_resolution": "unresolved"}
    assert "private" not in json.dumps(report)


def test_single_mount_when_fdinfo_is_unavailable(tmp_path, monkeypatch):
    checker = tool("check_workspace")
    entry = {"id": 12, "target": "/mnt/volume one", "fstype": "ext4",
             "options": "rw,umask=022,uid=bad,password=private"}
    monkeypatch.setattr(checker.shutil, "which", lambda name: "findmnt")
    monkeypatch.setattr(checker, "_mount_id", lambda path: None)
    monkeypatch.setattr(checker.subprocess, "run", lambda *a, **k:
                        subprocess.CompletedProcess([], 0, json.dumps({"filesystems": [entry]})))
    assert checker._linux_mount(tmp_path) == {
        "mount_entries": 1, "mount": "/mnt/volume one", "filesystem": "ext4",
        "options": ["rw", "umask=022"]}


def test_mount_diagnostic_failure_cannot_bypass_chmod(tmp_path, monkeypatch):
    checker = tool("check_workspace")

    def denied(*args, **kwargs):
        raise PermissionError(1, "operation denied")

    monkeypatch.setattr(checker, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setattr(checker.shutil, "which", lambda name: "findmnt")
    monkeypatch.setattr(checker.subprocess, "run", lambda *a, **k:
                        subprocess.CompletedProcess([], 0, "invalid JSON"))
    monkeypatch.setattr(checker.os, "chmod", denied)
    result = checker.probe(tmp_path)
    assert result["status"] == "FAIL"
    assert result["issues"][0]["operation"] == "chmod"
    assert result["issues"][0]["errno"] == 1
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("mode,expected", [(0o777, "PASS"), (0o644, "PASS"), (0o600, "FAIL")])
def test_translated_posix_modes_still_require_read_access(tmp_path, monkeypatch, mode, expected):
    checker = tool("check_workspace")
    # Model only the probe's own view of the mode without altering global OS state.
    monkeypatch.setattr(checker, "stat", SimpleNamespace(
        S_IMODE=lambda value: mode, S_IRGRP=checker.stat.S_IRGRP, S_IROTH=checker.stat.S_IROTH))
    monkeypatch.setattr(checker, "os", SimpleNamespace(
        name="posix", chmod=checker.os.chmod, fsync=checker.os.fsync, replace=checker.os.replace))
    result = checker.probe(tmp_path)
    assert result["status"] == expected
    assert result["effective_mode"] == oct(mode)
    if expected == "FAIL":
        assert result["issues"][0]["operation"] == "chmod"
        assert result["issues"][0]["errno"] == 1
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("method,operation", [
    ("chmod", "chmod"), ("rename", "rename"), ("replace", "publish-metadata"),
    ("unlink", "unlink"), ("open", "create"), ("fsync", "write"),
    ("mkdtemp", "mkdir"), ("rmtree", "cleanup"),
])
def test_workspace_operations_fail_closed(tmp_path, monkeypatch, method, operation):
    c = tool("check_workspace")
    target = {"rename": Path, "unlink": Path, "open": Path,
              "mkdtemp": c.tempfile, "rmtree": c.shutil}.get(method, c.os)
    original = getattr(target, method)
    denied = False

    def failure(*args, **kwargs):
        nonlocal denied
        if not denied:
            denied = True
            raise PermissionError(1, "operation denied")
        return original(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(target, method, failure)
        result = c.probe(tmp_path)
    assert result["status"] == "FAIL"
    assert result["issues"][0]["operation"] == operation
    assert result["issues"][0]["errno"] == 1
    if operation != "cleanup":
        assert list(tmp_path.iterdir()) == []


def test_installer_reads_qualified_paths_and_dynamic_version():
    installer = tool("install_local")
    rows = installer.packages(ROOT)
    assert [r["module"] for r in rows] == [
        "geo_data_prep", "mv_firms_panels", "rp1_analysis_v1", "ghana_fire_archive"
    ]
    assert all(r["version"] == "1.0.0" for r in rows)


@pytest.mark.parametrize("path", ["", "..", ".", "x/../y", "/tmp", "C:/bad", "x\\escape"])
def test_bad_paths(path, tmp_path):
    with pytest.raises(ValueError):
        tool("install_local").checked_path(tmp_path, path)


@pytest.mark.parametrize("failed", range(4))
def test_failed_step_retry_and_repeat(tmp_path, monkeypatch, failed):
    installer = tool("install_local")
    rows = [{"dist": str(i), "project": tmp_path / f"test project {i}"} for i in range(4)]
    done = set()
    calls = []

    def build(args):
        index = next(r["dist"] for r in rows if str(r["project"]) == args[-1])
        calls.append(index)
        assert all(s in args for s in ("--no-index", "--no-deps", "--no-build-isolation", "-e"))
        if len(calls) == failed + 1:
            raise RuntimeError("build failure")
        done.add(index)

    monkeypatch.setattr(installer, "state", lambda r: "READY" if r["dist"] in done else "MISSING")
    monkeypatch.setattr(installer, "checked_call", build)
    report = {"packages": {}}
    with pytest.raises(RuntimeError, match="build failure"):
        installer.install(rows, False, report)
    assert list(report["packages"].values()) == ["INSTALLED"] * failed + ["FAILED"] + ["PENDING"] * (3 - failed)
    installer.install(rows, False, report)
    assert len(done) == 4 and len(calls) == 5
    installer.install(rows, False, report)
    assert len(calls) == 5 and set(report["packages"].values()) == {"REUSED"}
    installer.install(rows, True, report)
    assert len(calls) == 9


@pytest.mark.parametrize("case", ["duplicate", "foreign", "wheel", "version", "no-entry"])
def test_distribution_identity(tmp_path, monkeypatch, case):
    installer = tool("install_local")
    row = dict(project=tmp_path, dist="pkg", version="1.0.0", scripts={"sample": "pkg:main"})

    class Dist:
        version = "0.0.1" if case == "version" else "1.0.0"
        metadata = {"Name": "Pkg"}
        entry_points = []

        def read_text(self, filename):
            return json.dumps({"dir_info": {"editable": case != "wheel"},
                               "url": (tmp_path.parent if case == "foreign" else tmp_path).as_uri()})

    monkeypatch.setattr(installer.metadata, "distributions",
                        lambda **kw: [Dist()] * (2 if case == "duplicate" else 1))
    if case in ("version", "no-entry"):
        assert installer.state(row) == "REFRESH"
    else:
        with pytest.raises(ValueError):
            installer.state(row)


def test_wrong_active_prefix(monkeypatch):
    installer = tool("install_local")
    monkeypatch.delenv("CONDA_PREFIX", raising=False)
    with pytest.raises(ValueError, match="Conda"):
        installer.environment()


def test_foreign_package_stops_before_first_install(monkeypatch):
    installer = tool("install_local")
    rows = [dict(dist="first"), dict(dist="foreign")]

    def state(row):
        if row["dist"] == "foreign":
            raise ValueError("foreign")
        return "MISSING"

    monkeypatch.setattr(installer, "state", state)
    monkeypatch.setattr(installer, "checked_call", lambda args: pytest.fail("pip was invoked"))
    with pytest.raises(ValueError, match="foreign"):
        installer.install(rows, False, {"packages": {}})


def test_source_checker_under_missing_imports(monkeypatch):
    qualifier = tool("qualify_source_checkout")
    installer = tool("install_local")
    rows = installer.packages(ROOT)
    monkeypatch.setattr(qualifier.runpy, "run_path", lambda *a: {
        "packages": lambda root: rows, "state": lambda r: "MISSING"})
    public = {r["module"] for r in rows} | {"rp1_ba_contracts.c3"}
    original = qualifier.importlib.import_module

    def absent(name, *args):
        if name in public:
            raise ModuleNotFoundError(name)
        return original(name, *args)

    monkeypatch.setattr(qualifier.importlib, "import_module", absent)
    with pytest.raises(SystemExit) as exc:
        qualifier.verify_import_origins()
    assert all(key in str(exc.value) for key in public)
    assert "install_local.py" in str(exc.value)


def test_help_without_local_packages():
    for name in ("install_local", "check_workspace", "qualify_source_checkout"):
        result = subprocess.run([sys.executable, "-I", "-S", "-B", str(ROOT / "tools" / f"{name}.py"), "--help"],
                                text=True, capture_output=True, timeout=30)
        assert result.returncode == 0, result.stderr

def test_actual_replace_failure_preserves_workspace(tmp_path, monkeypatch):
    checker = tool("check_workspace")
    original = checker.os.replace

    def fail_if_occupied(src, dst):
        if Path(dst).exists():
            raise PermissionError(1, "target locked")
        return original(src, dst)

    monkeypatch.setattr(checker.os, "replace", fail_if_occupied)
    result = checker.probe(tmp_path)
    assert result["issues"][0]["operation"] == "replace"
    assert not list(tmp_path.iterdir())


def test_packaging_metadata_chmod_failure(tmp_path, monkeypatch):
    checker = tool("check_workspace")
    original = checker.os.chmod

    def deny_metadata(path, mode, *args, **kwargs):
        if Path(path).name.startswith("tmp"):
            raise PermissionError(1, "permission denied")
        return original(path, mode, *args, **kwargs)

    monkeypatch.setattr(checker.os, "chmod", deny_metadata)
    result = checker.probe(tmp_path)
    assert result["issues"][0]["operation"] == "chmod-metadata"
    assert not list(tmp_path.iterdir())


def test_missing_origins_collected_together(monkeypatch):
    preflight = tool("preflight_environment")
    names = {"rp1_analysis_v1", "geo_data_prep", "mv_firms_panels", "ghana_fire_archive", "rp1_ba_contracts.c3"}
    original = preflight.importlib.import_module

    def fail(name, *args):
        if name in names:
            raise ModuleNotFoundError(name)
        return original(name, *args)

    monkeypatch.setattr(preflight.importlib, "import_module", fail)
    result = preflight._probe_origins(ROOT)
    assert result["status"] == "FAIL"
    assert set(result["details"]["origins"]) == names
    assert all(any(name in issue for issue in result["issues"]) for name in names)
