import json
import subprocess
import sys
from pathlib import Path

import pytest

from pytest_shardproof.diff import compare_runs
from pytest_shardproof.playwright import verify_playwright
from pytest_shardproof.playwright_selection import verify_lists
from pytest_shardproof.render import markdown, terminal

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "examples/playwright/reports"
PLAN = REPORTS / "list.json"
BASE = REPORTS / "base.json"
CURRENT = REPORTS / "current.json"
FIRST = REPORTS / "first.json"
SECOND = REPORTS / "second.json"
LIST_1 = REPORTS / "list-1.json"
LIST_2 = REPORTS / "list-2.json"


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


def test_list_overlap_uses_native_shard_numbers(tmp_path):
    other = updated(
        tmp_path, LIST_1, shard={"current": 2, "total": 2}, argv=["test", "--list"]
    )
    result = verify_lists(PLAN, 2, [other, LIST_1])
    assert result.status == "mismatch"
    detail = result.detail()
    assert len(detail["duplicates"]) == len(detail["unselected"]) == 5
    assert all(item["shards"] == [1, 2] for item in detail["duplicates"])
    assert "offers a refund" in result.render(show_ids=True)
    assert "offers a refund" not in result.render(markdown=True, show_ids=True)
    assert "cart.spec.js" not in result.render()
    assert verify_playwright(PLAN, 2, [LIST_1, LIST_2]).status == "incomplete"
    assert compare_runs("playwright", [PLAN], [LIST_1]).status == "incomplete"


def test_unscheduled_shards_matter_even_when_all_ids_are_selected(tmp_path):
    paths = [
        updated(tmp_path, source, shard={"current": i, "total": 3}, argv=["--list"])
        for i, source in enumerate((LIST_1, LIST_2), 1)
    ]
    result = verify_lists(PLAN, 2, paths)
    assert result.status == "mismatch" and result.unselected == []
    assert result.unscheduled_shards == [3]
    assert "--shard=N/3" in result.render()
    incomplete = verify_lists(PLAN, 3, paths)
    assert incomplete.status == "incomplete"
    assert incomplete.unselected is None and incomplete.unscheduled_shards is None


@pytest.mark.parametrize(
    "config",
    [
        {"version": "1.58.2"},
        {"filteredProjects": [{"name": "webkit"}]},
        {"shard": None},
        {"shard": {"current": 2, "total": 3}},
        {"shard": {"current": 2, "total": 10001}},
        {"argv": ["test", "--shard=2/2"]},
        {"reporter": [["json", {"onlyFailures": True}]]},
    ],
)
def test_incompatible_list_keeps_selection_unknown(tmp_path, config):
    other = updated(tmp_path, LIST_2, **config)
    result = verify_lists(PLAN, 2, [LIST_1, other])
    assert result.status == "incomplete"
    assert result.unselected is result.duplicates is result.unexpected is None
    assert result.detail()["unique"] is None
    assert "unknown" in result.render()


def test_legacy_lists_without_argv_can_have_an_empty_shard(tmp_path):
    paths = []
    for i, source in enumerate((PLAN, PLAN, LIST_2)):
        data = json.loads(source.read_text(encoding="utf-8"))
        del data["config"]["argv"]
        del data["config"]["filteredProjects"]
        data["config"]["version"] = "1.58.2"
        if i:
            data["config"]["shard"] = {"current": i, "total": 2}
        if i == 2:
            data["suites"] = []
            data["stats"]["skipped"] = 0
        path = tmp_path / f"legacy-{i}.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        paths.append(path)
    assert verify_lists(paths[0], 2, paths[1:]).status == "passed"
    assert verify_lists(paths[0], 2, paths[:2]).status == "incomplete"


def test_list_mode_validates_attempts_even_without_argv(tmp_path):
    executed = updated(tmp_path, FIRST, argv=None)
    assert verify_lists(PLAN, 2, [executed, LIST_2]).status == "incomplete"
    with pytest.raises(ValueError, match="without sharding"):
        verify_lists(LIST_1, 2, [LIST_1, LIST_2])
    with pytest.raises(ValueError, match="Cannot read Playwright plan"):
        verify_lists(tmp_path / "private", 2, [LIST_1, LIST_2])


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


@pytest.mark.parametrize(
    "argv",
    [
        None,
        ["--list", "--shard=1/2"],
        ["--list", "--shard", "1/2", "--", "cart.spec.js"],
        ["--list", "--", "--shards=2", "--shard-timeout", "filter--shard=1/2"],
    ],
)
def test_missing_shard_without_evidence_keeps_generic_error(tmp_path, argv):
    job = updated(tmp_path, PLAN, argv=argv)
    result = verify_lists(PLAN, 2, [job, LIST_2])
    assert result.errors == ["List 1: Generate each job list with --list and --shard"]


def test_shard_hint_requires_missing_metadata_and_a_sharded_run(tmp_path):
    argv = ["test", "--", "private-file", "--shard", "1/2"]
    job = updated(tmp_path, BASE, argv=argv)
    assert verify_playwright(PLAN, 1, [job]).status == "passed"
    result = verify_playwright(PLAN, 2, [job, SECOND])
    diff = compare_runs(
        "playwright",
        [FIRST, SECOND],
        [job, updated(tmp_path, SECOND)],
        reports_per_run=2,
    )
    for check in (result, diff):
        assert check.status == "incomplete"
        assert "--shard after --" in check.errors[0]
        assert "private-file" not in str(check.errors)
    numbered = updated(tmp_path, FIRST, argv=argv)
    assert verify_playwright(PLAN, 2, [numbered, SECOND]).status == "passed"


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
    preflight = [archive, "--plan", PLAN, "--shards", "2", "--lists", LIST_1]
    assert "selection: PASSED" in run(*preflight, "--lists", LIST_2, "--strict")
    assert "unknown" in run(*preflight, LIST_2, "private-*.json", code=2)
    run(*preflight, "--reports", SECOND, code=2)
    local = tmp_path / "local.json"
    local.write_bytes(LIST_2.read_bytes())
    run(*preflight, local, "--json", local, code=2)
    assert local.read_bytes() == LIST_2.read_bytes()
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
