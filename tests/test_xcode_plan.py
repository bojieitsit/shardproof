import json
import subprocess
import sys
from pathlib import Path

import pytest

from pytest_shardproof.xcode_plan import compare_plans, plan_markdown, plan_terminal

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "examples/plans/base.xctestplan"
CURRENT = ROOT / "examples/plans/current.xctestplan"
FIRST = "CartTests/testEmpty()"
SECOND = "CartTests/testCheckout()"


def entry(*selectors, name="ShopTests", **options):
    return {
        "target": {
            "containerPath": "container:Shop.xcodeproj",
            "name": name,
            "identifier": name,
        },
        "selectedTests": list(selectors),
        **options,
    }


def plan(path, *targets, **options):
    data = {"version": 1, "testTargets": list(targets), **options}
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_reordered_targets_and_selectors_preserve_identity(tmp_path):
    other = entry(FIRST, name="AnotherTarget")
    base = plan(tmp_path / "a", entry(FIRST, SECOND, "SharedSuite"), other)
    current = plan(tmp_path / "b", other, entry("SharedSuite", SECOND, FIRST))
    result = compare_plans(base, current)
    assert result.status == "passed"
    assert result.base_selectors == result.current_selectors == 4
    assert result.removed == result.added == []


def test_moving_a_method_between_targets_is_visible(tmp_path):
    base = plan(tmp_path / "a", entry(FIRST, SECOND), entry(FIRST, name="Other"))
    current = plan(tmp_path / "b", entry(FIRST), entry(FIRST, SECOND, name="Other"))
    report = compare_plans(base, current)
    assert report.status == "mismatch"
    assert report.base_selectors == report.current_selectors == 3
    assert report.removed[0].target == "ShopTests"
    assert report.added[0].target == "Other"
    assert report.removed[0].selector == report.added[0].selector == SECOND


@pytest.mark.parametrize(
    "target",
    [
        entry(),
        entry("CartTests"),
        entry("CartTests", FIRST),
        entry(FIRST, skippedTests=[SECOND]),
        entry(FIRST, enabled=False),
        entry(FIRST, name="Different"),
        entry(FIRST, parallelizable=True),
        entry(FIRST, FIRST),
        entry(FIRST, "Suite/Nested/case"),
        entry("Suite/*"),
        entry("Suite/"),
        entry("Suite/\ntest"),
        entry(""),
        entry(None),
        entry({"name": "Suite"}),
        entry(FIRST, target=None),
        None,
        {},
        {"target": {}},
        {"target": entry()["target"]},
        {"target": entry()["target"], "selectedTests": {"suites": []}},
    ],
)
def test_unsupported_target_cannot_produce_a_verdict(tmp_path, target):
    base = plan(tmp_path / "a", entry(FIRST, SECOND))
    current = plan(tmp_path / "b", target)
    report = compare_plans(base, current)
    assert report.status == "incomplete" and report.errors
    assert report.removed is report.added is None
    assert "unknown" in plan_markdown(report)
    assert "CartTests" not in plan_terminal(report, show_ids=False)


@pytest.mark.parametrize(
    "data",
    [
        b"[]",
        b"\xff",
        b'{"version":1,"version":1}',
        b"{",
        b'{"testTargets":[],"version":1}',
        b'{"version":true}',
        b'{"version":2}',
        b'{"version":1,"testTargets":null}',
    ],
)
def test_invalid_plan_does_not_pass(tmp_path, data):
    path = tmp_path / "invalid.xctestplan"
    path.write_bytes(data)
    assert compare_plans(path, CURRENT).status == "incomplete"


def test_reject_same_file_duplicate_targets_and_changed_filters(tmp_path):
    base = plan(tmp_path / "a", entry(FIRST))
    assert compare_plans(base, base).status == "incomplete"
    duplicate = plan(tmp_path / "b", entry(FIRST), entry(SECOND))
    assert compare_plans(base, duplicate).status == "incomplete"
    filtered = plan(tmp_path / "c", entry(FIRST), defaultOptions={"testLanguage": "de"})
    assert compare_plans(base, filtered).status == "incomplete"


def invoke(folder, *flags, code=0):
    args = [
        sys.executable,
        "-m",
        "pytest_shardproof",
        "xcode",
        "--compare-plans",
        str(BASE),
        str(CURRENT),
        *flags,
    ]
    run = subprocess.run(
        args, cwd=folder, check=False, text=True, capture_output=True, timeout=30
    )
    assert run.returncode == code, run.stdout + run.stderr
    assert "Traceback" not in run.stderr
    return run.stdout


def test_warning_privacy_and_overwrite(tmp_path):
    for _ in range(2):
        text = invoke(
            tmp_path, "--json", "out.json", "--markdown", "out.md", "--summary-only"
        )
        assert "Warning only" in text
        assert SECOND not in text and "ShopTests" not in text
        assert SECOND not in (tmp_path / "out.md").read_text()
        assert SECOND in (tmp_path / "out.json").read_text()
    original = tmp_path / "unrelated.json"
    original.write_text("untouched")
    invoke(tmp_path, "--json", str(original), code=2)
    assert original.read_text() == "untouched"


@pytest.mark.parametrize(
    "extra",
    [
        ["--results", "results.json"],
        ["--shards", "0"],
        ["--plan", "jobs.json"],
        ["--demo"],
        ["--compare-plans", "a", "b"],
        ["--json", "result", "--markdown", "result"],
    ],
)
def test_reject_mixed_modes_and_output_collisions(tmp_path, extra):
    invoke(tmp_path, *extra, code=2)
    assert not (tmp_path / "result").exists()


def test_standalone_plan_comparison_and_missing_input(tmp_path):
    subprocess.run(
        [sys.executable, "-IS", str(ROOT / "scripts/build_xcode.py")],
        cwd=tmp_path,
        check=True,
    )
    for current, code in [(BASE, 0), ("missing", 2)]:
        process = subprocess.run(
            [
                sys.executable,
                "-IS",
                "dist/shardproof-xcode.pyz",
                "--compare-plans",
                str(CURRENT),
                str(current),
                "--strict",
                "--json",
                "detail.json",
            ],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        assert process.returncode == code, process.stderr
        detail = json.loads((tmp_path / "detail.json").read_text())
        if code == 0:
            assert detail["status"] == "passed" and detail["removed"] == []
            assert detail["added"][0]["selector"] == SECOND
        else:
            assert detail["status"] == "incomplete"
            assert detail["removed"] is detail["added"] is None


def test_typo_while_adding_methods(tmp_path):
    base = plan(tmp_path / "old", entry(FIRST, SECOND))
    typo = "CartTess/testCheckout()"
    current = plan(tmp_path / "new", entry(FIRST, typo, "CartTests/testRemove()"))
    report = compare_plans(base, current)
    assert report.current_selectors > report.base_selectors
    assert report.status == "mismatch"
    assert [s.selector for s in report.removed] == [SECOND]
    assert typo in [s.selector for s in report.added]


def test_symlink_loop_does_not_crash(tmp_path):
    path = tmp_path / "loop.xctestplan"
    try:
        path.symlink_to(path)
    except OSError:
        pytest.skip("Symlinks unavailable")
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest_shardproof",
            "xcode",
            "--compare-plans",
            str(BASE),
            str(path),
            "--json",
            "out.json",
        ],
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
        timeout=30,
    )
    assert result.returncode == 2
    assert "Traceback" not in result.stderr
