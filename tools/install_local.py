"""Install the configured local distributions in a dedicated Conda prefix."""
from __future__ import annotations

import argparse
import importlib
import importlib.metadata as metadata
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import sysconfig
from urllib.parse import urlsplit
from urllib.request import url2pathname

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = "RP1_Project/rp1_analysis/config/qualification_contract.yml"
WORKSPACE = runpy.run_path(str(ROOT / "tools/check_workspace.py"))


def checked_path(root, value):
    if not isinstance(value, str) or not value or ":" in value or "\\" in value:
        raise ValueError(f"Invalid relative package path {value!r}")
    token = Path(value)
    if token.anchor or ".." in token.parts or not token.parts:
        raise ValueError(f"Unsafe package path {value!r}")
    path = root / token
    if path.resolve(strict=True) != path or not path.is_dir():
        raise ValueError(f"Missing or linked package path {value!r}")
    return path


def declared_version(config, source, module):
    import ast
    if "version" in config["project"]:
        return config["project"]["version"]
    attr = config["tool"]["setuptools"]["dynamic"]["version"]["attr"].split(".")
    if attr[0] != module or not all(token.isidentifier() for token in attr):
        raise ValueError("Invalid version attribute")
    path = source.joinpath(*attr[:-1]).with_suffix(".py")
    if path.resolve() != path:
        raise ValueError("Linked version file")
    for node in ast.parse(path.read_bytes()).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == attr[-1] for t in node.targets):
            return ast.literal_eval(node.value)
    raise ValueError(f"Expected a literal version in {path}")


def packages(root):
    import tomllib
    import yaml
    from packaging.utils import canonicalize_name
    from packaging.requirements import Requirement
    from packaging.specifiers import SpecifierSet

    contract = yaml.safe_load((root / CONTRACT).read_text(encoding="utf-8"))
    if contract["schema_version"] != "rp1-qualification-contract-v1":
        raise ValueError("Unsupported package contract")
    rows = contract["packages"]
    if not isinstance(rows, list) or len(rows) != 4:
        raise ValueError("The release requires four local distributions")
    seen = set()
    result = []
    for row in rows:
        folder = checked_path(root, row["project_root"])
        source = checked_path(root, row["source_root"])
        if not source.is_relative_to(folder) or source == folder:
            raise ValueError(f"Source outside project: {source}")
        pyproject = folder / "pyproject.toml"
        if pyproject.resolve() != pyproject:
            raise ValueError(f"Linked package declaration: {pyproject}")
        config = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        project = config["project"]
        dist = canonicalize_name(row["distribution"])
        module = row["module"]
        if not module.isidentifier() or canonicalize_name(project["name"]) != dist:
            raise ValueError(f"Incorrect package identity in {folder}")
        init = source / module / "__init__.py"
        if not init.is_file() or init.resolve() != init:
            raise ValueError(f"Missing or linked source: {init}")
        for token in (("dist", dist), ("module", module), ("folder", folder)):
            if token in seen:
                raise ValueError(f"Duplicate package identity {token}")
            seen.add(token)
        if not SpecifierSet(project.get("requires-python", "")).contains(platform_version()):
            raise ValueError(f"{dist} requires a different Python version")
        for spec in config["build-system"]["requires"]:
            req = Requirement(spec)
            if req.marker and not req.marker.evaluate():
                continue
            if req.url or not req.specifier.contains(metadata.version(req.name)):
                raise ValueError(f"Build dependency not satisfied: {spec}")
        result.append(dict(project=folder, source=source, dist=dist, module=module,
                           version=declared_version(config, source, module), scripts=project.get("scripts", {})))
    return result


def platform_version():
    return ".".join(str(n) for n in sys.version_info[:3])


def environment():
    if sys.version_info[:2] != (3, 13):
        raise ValueError("Activate the dedicated Python 3.13 environment first.")
    prefix = Path(sys.prefix).resolve()
    selected = os.environ.get("CONDA_PREFIX")
    if not selected or Path(selected).resolve() != prefix or not (prefix / "conda-meta/history").is_file():
        raise ValueError("Activate the dedicated Conda environment for this project.")
    if os.environ.get("CONDA_DEFAULT_ENV") == "base" or (
        (prefix / "condabin").is_dir() and (prefix / "envs").is_dir()
    ):
        raise ValueError("Use a dedicated Conda environment, not base.")


def state(row):
    """Distinguish a prefix installation from source-generated egg-info on sys.path."""
    from packaging.utils import canonicalize_name
    sites = {sysconfig.get_path(k) for k in ("purelib", "platlib")}
    matches = [d for d in metadata.distributions(name=row["dist"], path=sorted(sites))
               if canonicalize_name(d.metadata.get("Name", "")) == row["dist"]]
    if not matches:
        return "MISSING"
    if len(matches) != 1:
        raise ValueError(f"Duplicate metadata for {row['dist']}")
    dist = matches[0]
    direct = json.loads(dist.read_text("direct_url.json") or "{}")
    url = urlsplit(direct.get("url", ""))
    if (not direct.get("dir_info", {}).get("editable") or url.scheme != "file"
            or url.netloc not in ("", "localhost")
            or Path(url2pathname(url.path)).resolve() != row["project"]):
        raise ValueError(f"{row['dist']} is not editable from this checkout. Use a fresh prefix.")
    if dist.version != row["version"]:
        return "REFRESH"
    scripts = {ep.name: ep.value for ep in dist.entry_points if ep.group == "console_scripts"}
    for command, target in row["scripts"].items():
        path = shutil.which(command)
        if scripts.get(command) != target or not path or not Path(path).resolve().is_relative_to(Path(sys.prefix).resolve()):
            return "REFRESH"
    return "READY"


def checked_call(args):
    result = subprocess.run([sys.executable, "-I", "-B", *args], cwd=ROOT, check=False)
    if result.returncode:
        raise RuntimeError(f"Command failed ({result.returncode}): {' '.join(map(str, args))}")


def install(rows, refresh, report):
    steps = report["packages"]
    for row in rows:
        steps[row["dist"]] = "PENDING"
    # Refuse a mixed prefix before changing any package.
    initial = {row["dist"]: state(row) for row in rows}
    for row in rows:
        dist = row["dist"]
        steps[dist] = "FAILED"
        if initial[dist] != "READY" or refresh:
            print(f"Installing {dist} from {row['project']}", flush=True)
            checked_call(["-m", "pip", "install", "--disable-pip-version-check",
                          "--no-build-isolation", "--no-deps", "--no-index",
                          "-e", str(row["project"])])
        if state(row) != "READY":
            raise RuntimeError(f"{dist}: verify the activated prefix, CLI paths and editable metadata")
        steps[dist] = "INSTALLED" if refresh or initial[dist] != "READY" else "REUSED"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="Reinstall from this same checkout")
    parser.add_argument("--json-out", type=Path, help="New report path outside the project")
    args = parser.parse_args(argv)
    report = dict(schema_version=1, status="FAIL", prefix=sys.prefix, executable=sys.executable,
                  root=str(ROOT), packages={})
    try:
        if args.json_out and (args.json_out.exists() or args.json_out.resolve().is_relative_to(ROOT)
                              or not args.json_out.parent.is_dir()):
            raise ValueError("Choose a new evidence file in an existing external directory")
        environment()
        rows = packages(ROOT)
        report["expected_versions"] = {row["dist"]: row["version"] for row in rows}
        check = WORKSPACE["check"]([ROOT, WORKSPACE["temporary_root"](),
                                    *(r["source"] for r in rows)])
        report["workspace"] = check
        if check["status"] != "PASS":
            WORKSPACE["show"](check)
            raise RuntimeError("Workspace test failed before pip was invoked")
        install(rows, args.refresh, report)
        checked_call(["-m", "pip", "check"])
        checked_call(["tools/qualify_source_checkout.py", "--origins-only"])
        report["status"] = "PASS"
    except Exception as exc:
        report["issue"] = f"{type(exc).__name__}: {exc}"
        print(report["issue"], file=sys.stderr)
        print("Stop here. See docs/troubleshooting.md. Retry in the same "
              "dedicated environment only after correcting the reported issue.", file=sys.stderr)
    if args.json_out:
        try:
            WORKSPACE["save_report"](args.json_out, report)
        except (OSError, ValueError) as exc:
            print(f"Evidence error: {exc}", file=sys.stderr)
            report["status"] = "FAIL"
    for dist, status in report["packages"].items():
        print(status, dist)
    print("PROJECT_INSTALLATION=" + report["status"])
    return int(report["status"] != "PASS")


if __name__ == "__main__":
    raise SystemExit(main())
