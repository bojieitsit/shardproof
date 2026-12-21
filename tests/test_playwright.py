import json
import subprocess
import sys
from pathlib import Path

import pytest

from pytest_shardproof.diff import compare_runs
from pytest_shardproof.playwright import verify_playwright
from pytest_shardproof.render import markdown, terminal

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "examples/playwright/reports"
PLAN = REPORTS / "list.json"
BASE = REPORTS / "base.json"
CURRENT = REPORTS / "current.json"
FIRST = REPORTS / "first.json"
SECOND = REPORTS / "second.json"


def updated(tmp_path, source, **config):
    data = json.loads(source.read_text(encoding="utf-8"))
    data["config"].update(config)
    path = tmp_path / source.name
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_playwright_native_ids_distinguish_retries_from_overlap(tmp_path):
    other = updated(tmp_path, FIRST, shard={"current": 2, "total": 2})
    report = verify_playwright(PLAN, 2, [other, FIRST])
    assert report.status == "mismatch"
    assert len(report.missing) == len(report.duplicates) == 5
    assert all(indices == [1, 2] for indices in report.duplicates.values())
    assert not report.repeats
    assert "offers a refund" in terminal(report, runner="Playwright")
    assert "offers a refund" not in markdown(report, runner="Playwright")


@pytest.mark.parametrize(
    "files",
    [[FIRST], [FIRST, FIRST], [BASE, CURRENT], [BASE, SECOND], [FIRST, SECOND, BASE]],
)
def test_require_one_report_per_native_shard(files):
    result = verify_playwright(PLAN, 2, files)
    assert result.status == "incomplete"
    assert result.missing == []
    assert "unknown" in markdown(result, runner="Playwright")


def test_playwright_single_job():
    assert verify_playwright(PLAN, 1, [BASE]).status == "passed"
    assert len(verify_playwright(PLAN, 1, [CURRENT]).missing) == 2


def test_incompatible_playwright_versions(tmp_path):
    alt = updated(tmp_path, BASE, version="1.0")
    assert verify_playwright(PLAN, 1, [alt]).status == "incomplete"
    diff = compare_runs("playwright", [BASE], [alt])
    assert diff.status == "incomplete"
    assert diff.missing is None
    assert "Playwright" in diff.render()


def test_sharded_playwright_diff(tmp_path):
    paths = [updated(tmp_path, src) for src in (FIRST, SECOND)]
    clean = compare_runs("playwright", [FIRST, SECOND], paths[::-1], reports_per_run=2)
    assert clean.status == "passed"
    assert clean.base_unique == clean.current_unique == 10
    for invalid in ([FIRST], [BASE], [PLAN]):
        assert compare_runs("playwright", [BASE], invalid).status == "incomplete"
    paths[1] = updated(tmp_path, SECOND, shard={"current": 1, "total": 2})
    result = compare_runs("playwright", [FIRST, SECOND], paths, reports_per_run=2)
    assert result.status == "incomplete"
    assert result.missing is None


def test_playwright_skip_change(tmp_path):
    data = json.loads(BASE.read_text(encoding="utf-8"))
    spec = next(
        spec
        for spec in data["suites"][0]["specs"]
        if spec["title"] == "offers a refund"
    )
    case = spec["tests"][0]
    case.update(
        status="skipped",
        expectedStatus="skipped",
        results=[{"retry": 0, "status": "skipped"}],
    )
    data["stats"]["skipped"] += 1
    data["stats"]["expected"] -= 1
    path = tmp_path / "skipped.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    diff = compare_runs("playwright", [BASE], [path])
    assert diff.status == "mismatch"
    assert diff.detail()["newly_skipped"] == [
        [case["projectId"], "cart.spec.js", "offers a refund"]
    ]
    assert "refund" not in diff.render(markdown=True)


def test_playwright_standalone(tmp_path):
    def run(*args, code=0):
        proc = subprocess.run(
            [sys.executable, "-IS", *args],
            cwd=tmp_path,
            text=True,
            capture_output=True,
            check=False,
            timeout=30,
        )
        assert proc.returncode == code, proc.stdout + proc.stderr
        return proc.stdout

    for command in ("playwright", "diff"):
        run(ROOT / f"scripts/build_{command}.py")
    archive = "dist/shardproof-playwright.pyz"
    args = [
        archive,
        "--plan",
        PLAN,
        "--shards",
        "2",
        "--reports",
        FIRST,
        "--markdown",
        "table.md",
        "--summary-only",
    ]
    table = tmp_path / "table.md"
    assert "PASSED" in run(*args, "--reports", SECOND)
    assert "Playwright" in table.read_text()
    assert "warning" not in run(*args, "--reports", "private-*.json", code=2).lower()
    assert "unknown" in table.read_text()
    assert "private" not in run(*args, "--reports", "private-*.json", code=2)
    assert "MISMATCH" in run(
        "dist/shardproof-diff.pyz",
        "playwright",
        "--base",
        BASE,
        "--current",
        CURRENT,
        "--strict",
        code=1,
    )


def test_browser_change_under_an_unchanged_project_name(tmp_path):
    selected = json.loads(BASE.read_text(encoding="utf-8"))["config"][
        "filteredProjects"
    ]
    original = BASE
    selected[1]["use"]["browserName"] = "chromium"
    alt = updated(tmp_path, BASE, filteredProjects=selected)
    diff = compare_runs("playwright", [original], [alt])
    assert diff.status == "incomplete"
    assert diff.missing is None
