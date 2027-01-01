"""Check that the main runbook agrees with the executable public interfaces.

These checks inspect source declarations and prose; they do not acquire data,
execute workflow stages, read credentials or assert scientific outcomes.
"""
from __future__ import annotations

import ast
import importlib.util
import json
from pathlib import Path
import re
import shlex

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
LINK_SPEC = importlib.util.spec_from_file_location(
    'documented_workflow_links', ROOT / 'tools/documentation_links.py')
LINKS = importlib.util.module_from_spec(LINK_SPEC)
LINK_SPEC.loader.exec_module(LINKS)


def readme() -> str:
    return README.read_text(encoding="utf-8")


def public_workflow_arguments() -> tuple[set[str], set[str]]:
    tree = ast.parse((ROOT / "tools/run_workflow.py").read_text(encoding="utf-8"))
    flags, steps = set(), set()
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "add_argument"):
            continue
        for arg in node.args:
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                if arg.value.startswith("--"):
                    flags.add(arg.value)
                elif arg.value == "step":
                    for keyword in node.keywords:
                        if keyword.arg == "choices":
                            steps.update(ast.literal_eval(keyword.value))
    assert steps, "The workflow's declared public steps could not be inspected"
    return flags, steps


def guide(name: str) -> str:
    return (ROOT / "docs" / name).read_text(encoding="utf-8")


def commands(text: str, script: str) -> list[list[str]]:
    paragraphs = re.findall(r"^```bash\n(.*?)^```$", text, re.MULTILINE | re.DOTALL)
    lines = re.sub(r"\\\n\s*", " ", "\n".join(paragraphs)).splitlines()
    return [shlex.split(line) for line in lines if line.startswith("python " + script + " ")]


def test_readme_contains_one_ordered_five_stage_route():
    headings = re.findall(r"^## (\d+)\. (.+)$", readme(), flags=re.MULTILINE)
    assert [int(number) for number, _ in headings] == list(range(1, 15))
    assert [title for _, title in headings] == [
        "Introduction", "Environment setup", "Study design and data requirements",
        "Stage 1 \u2014 Prepare the analytical geography",
        "Stage 2 \u2014 Prepare the burned-area observations",
        "Stage 3 \u2014 Acquire and process active-fire observations",
        "Stage 4 \u2014 Assemble the monthly datasets",
        "Stage 5 \u2014 Run the analysis notebook",
        "Generate presentation figures", "Expected outputs", "Additional documentation",
        "Data availability and attribution", "Citation", "Licence",
    ]
    assert "git clone https://github.com/nkwasey/ghana-fire-dynamics-analysis.git" in readme()


def test_public_guides_are_linked_and_use_bash():
    section = readme().split("## 11. Additional documentation")[1].split("## 12.")[0]
    guides = re.findall(r"\]\(docs/([^/)]+\.md)\)", section)
    assert len(guides) == len(set(guides)) == 15
    assert set(guides) == {path.name for path in (ROOT / "docs").glob("*.md")}
    for text in (readme(), *(guide(name) for name in guides)):
        assert "```powershell" not in text.lower()
        assert "```sh\n" not in text
        assert len(re.findall(r"^```", text, re.MULTILINE)) % 2 == 0


def test_main_workflow_examples_use_real_cli_and_one_identity():
    flags, steps = public_workflow_arguments()
    examples = commands(readme(), "tools/run_workflow.py")
    assert [command[-1] for command in examples] == [
        "geo", "consolidate-ba", "archive-plan", "archive", "archive-admit",
        "firms", "merge", "analysis-inputs",
    ]
    assert 'export RUN_ID=ghana_fire_dynamics' in readme()
    for command in examples:
        assert command[-1] in steps
        assert {token for token in command if token.startswith("--")} <= flags
        assert command[command.index("--config") + 1] == "configs/workflow.json"
        assert command[command.index("--run-id") + 1] == "$RUN_ID"
        if command[-1] in {"consolidate-ba", "merge", "analysis-inputs"}:
            assert command[command.index("--profile") + 1] == "c3"
    ba = examples[1]
    config = json.loads((ROOT / "configs/workflow.json").read_text(encoding="utf-8"))
    assert ba[ba.index("--ba-input-dir") + 1] == config["ba_preparation"]["c3"]["input_dir"]
    assert ba[ba.index("--boundary-label") + 1] == "approved_boundary_release"


def test_verify_then_install_then_configure_before_stage_one():
    text = readme()
    order = [
        "tools/package_clean_source.py audit --checkout .",
        "tools/package_clean_source.py audit --staged .",
        "python -I -B tools/check_workspace.py &&",
        "conda env create -n ghana-fire-dynamics -f environment.yml &&",
        "conda activate ghana-fire-dynamics",
        "python -I -B tools/install_local.py &&",
        "python -m pip check",
        "python tools/qualify_source_checkout.py --origins-only",
        "python tools/preflight_environment.py",
        "configs/workflow.json",
        "export RUN_ID=ghana_fire_dynamics",
        "## 4. Stage 1",
    ]
    locations = [text.index(marker) for marker in order]
    assert locations == sorted(locations)
    assert "conda env update" not in text
    assert "python -m ipykernel install --user" not in text
    assert "python -m ipykernel install --sys-prefix --name ghana-fire-dynamics" in text
    assert "CANONICAL_INPUT_IDENTITY=MATCH" in text


def test_existing_archive_route_changes_only_the_archive_selection():
    assert "(docs/reproducibility.md)" in readme().split("## 4. Stage 1")[0]
    assert "(firms.md)" in guide("reproducibility.md")
    text = guide("firms.md")
    assert "--config configs/workflow_local.json" in text
    assert "configs/workflow_archive_existing.example.json" in text
    default = json.loads((ROOT / "configs/workflow.json").read_text(encoding="utf-8"))
    reuse = json.loads((ROOT / "configs/workflow_archive_existing.example.json").read_text(encoding="utf-8"))
    choice = reuse["firms_archive"]
    assert choice.pop("manifest")
    assert choice["mode"] == "existing"
    choice["mode"] = "build"
    assert reuse == default


def test_stage_three_owns_both_firms_components():
    section = readme().split("## 6. Stage 3", 1)[1].split("## 7. Stage 4", 1)[0]
    assert "rp1_firms_archive" in section and "rp1_mv_firms_panels" in section
    examples = commands(section, "tools/run_workflow.py")
    assert [example[-1] for example in examples] == ["archive-plan", "archive", "archive-admit", "firms"]
    assert {example[example.index("--run-id") + 1] for example in examples} == {"$RUN_ID"}
    assert "[NASA FIRMS key setup](docs/firms.md)" in section
    assert "viirs_frp_integrity_summary.json" in section and "(docs/frp_method.md)" in section
    assert "unset FIRMS_MAP_KEY" in section


def test_documented_study_settings_equal_default_workflow():
    block = re.search(r"```json\n(.*?)\n```", guide("study_design.md"), re.DOTALL)
    assert block is not None
    documented = json.loads(block.group(1))["study"]
    configured = json.loads((ROOT / "configs/workflow.json").read_text(encoding="utf-8"))["study"]
    assert documented == configured


def test_interactive_scan_route_precedes_controlled_alternative():
    section = readme().split("## 8. Stage 5", 1)[1].split("## 9. Generate", 1)[0]
    assert 'export RP1_NOTEBOOK_RUN_ID="$RUN_ID"' in section
    notebook = "ghana_fire_dynamics_analysis.ipynb"
    assert notebook in section and (ROOT / "RP1_Project/rp1_analysis" / notebook).is_file()
    assert section.index("04-01") < section.index("04-02") < section.index("RESULTS_VALIDATED")
    assert section.index("RESULTS_VALIDATED") < section.index("90 and 99")
    assert 'validate_run.py --run-id "$RUN_ID"' in section and "--allow-partial" not in section
    scans = guide("satscan.md")
    controlled = guide("reproducibility.md")
    for name in ("MCD64A1_POISSON_PRIMARY", "VIIRS_STP_PRIMARY", "MCD64A1_POISSON_GT50"):
        assert name + ".prm" in section and name + ".prm" in scans
        assert name in controlled
    for expected in ("out/runs/<run_id>_sec", "<prefix>.col.txt",
                     "<prefix>.gis.txt", "EXTERNAL_RESULTS_REQUIRED"):
        assert expected in scans
    assert "RP1_ANALYSIS_V1_RUN_VALIDATION=PASS" in section and "RP1_ANALYSIS_V1_RUN_VALIDATION=PASS" in controlled
    steps = ['rp1-analysis satscan prepare --run-id "${RUN_ID}_sec"',
             "scripts/execute_satscan_with_evidence.py",
             'scripts/execute_notebook.py --run-id "$RUN_ID"',
             'scripts/validate_run.py --run-id "$RUN_ID"']
    assert [controlled.index(step) for step in steps] == sorted(controlled.index(step) for step in steps)
    assert "--allow-partial" in guide("testing.md")
    assert section.index("docs/reproducibility.md#record-a-complete-execution") < section.index("jupyter lab")
    assert "QUALIFIED_EXECUTION_EVIDENCE" in controlled
    assert "--expected-manifest-sha256" in controlled
    for instructions in (controlled, scans):
        block, = (body for body in re.findall(r"```bash\n(.*?)```", instructions, re.DOTALL)
                  if "for model in " in body)
        assert block.index("set -eu") < block.index("for model in ")
        assert "|| break" not in block


def test_presentation_commands_follow_documented_analysis_identity():
    section = readme().split("## 9. Generate", 1)[1].split("## 10. Expected", 1)[0]
    script = "scripts/export_presentation_figures.py"
    main = commands(section, script)
    assert len(main) == 1 and "--all" in main[0]
    examples = commands(guide("presentation_figures.md"), script)
    assert examples[0][-1] == "--list"
    assert all(any(flag in cmd for cmd in examples) for flag in ("--all", "--figure", "--group"))
    for command in [*main, *examples[1:]]:
        assert command[command.index("--run-dir") + 1] == "out/runs/${RUN_ID}_close"
        assert "--output-dir" in command
    assert "26 illustrations" in section and "52 image files" in section


def test_local_markdown_document_links_resolve():
    broken = []
    for path in ROOT.rglob("*.md"):
        if any(part in {"out", ".git", "dist", "build", "__pycache__", ".pytest_cache"} for part in path.relative_to(ROOT).parts):
            continue
        broken.extend((path.relative_to(ROOT).as_posix(), item)
                      for item in LINKS.local_link_issues(path))
    assert not broken, broken


def test_key_setup_is_local_and_does_not_print_the_key():
    text = guide("firms.md")
    for source in (readme(), text):
        assert 'read -r -s -p "NASA FIRMS MAP_KEY: " FIRMS_MAP_KEY' in source
        assert "unset FIRMS_MAP_KEY" in source
        assert not re.search(r"print\(os\.(?:getenv\(['\"]FIRMS_MAP_KEY|environ\[['\"]FIRMS_MAP_KEY)", source)
        assert not re.search(r"(?m)^(?:echo|printf)\b.*\$FIRMS_MAP_KEY", source)
    assert "outside" in text and "key_file" in text
    assert "origin" in text and "troubleshooting.md" in text


def test_documentation_has_no_known_utf8_corruption():
    markers = ("\u00e2\u20ac", "\ufffd", "\u00ef\u00bb\u00bf")
    corrupted = []
    for path in ROOT.rglob("*.md"):
        if any(part in {"out", ".git", "dist", "build", ".pytest_cache"} for part in path.relative_to(ROOT).parts):
            continue
        text = path.read_text(encoding="utf-8")
        if any(marker in text for marker in markers):
            corrupted.append(path.relative_to(ROOT).as_posix())
    assert not corrupted, corrupted
