import json
from pathlib import Path

import pytest

from pytest_shardproof.playwright_report import read_playwright


def report(expected="passed", status="expected", attempts=("passed",)):
    case = {
        "projectId": "",
        "projectName": "",
        "expectedStatus": expected,
        "status": status,
        "results": [{"retry": i, "status": s} for i, s in enumerate(attempts)],
    }
    file = "tests/cart.spec.ts"
    spec = {"file": file, "title": "checkout", "tests": [case]}
    return {
        "config": {
            "version": "1.66.1",
            "projects": [{"id": "", "name": "", "repeatEach": 1}],
            "shard": None,
        },
        "suites": [{"file": file, "title": file, "specs": [spec]}],
        "errors": [],
        "stats": {
            key: int(status == key)
            for key in ("expected", "unexpected", "skipped", "flaky")
        },
    }


def read(tmp_path: Path, data: dict, *, plan=False):
    path = tmp_path / "report.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return read_playwright(path, plan=plan)


def test_logical_identity_across_projects_and_nested_suites(tmp_path):
    data = report()
    config = data["config"]
    config["projects"].append({"id": "web1", "name": "web", "repeatEach": 1})
    config["filteredProjects"] = [{"name": "web"}, {"name": ""}]
    root = data["suites"][0]
    spec = root["specs"].pop()
    spec.update(file="helper.ts", id="opaque", line=4)
    spec["tests"].append(dict(spec["tests"][0], projectId="web1", projectName="web"))
    root["suites"] = [
        {
            "title": "café > sale",
            "specs": [],
            "suites": [{"title": "", "specs": [spec]}],
        }
    ]
    data["stats"]["expected"] = 2
    before = read(tmp_path, data)
    assert before.cases == {
        '["","tests/cart.spec.ts","café > sale","checkout"]': "passed",
        '["web1","tests/cart.spec.ts","café > sale","checkout"]': "passed",
    }
    spec.update(line=20, id="different")
    config["projects"].reverse()
    config["filteredProjects"].reverse()
    config.update(rootDir="/tmp", workers=3, grep="sale")
    assert read(tmp_path, data) == before
    config["version"] = "1.66.2"
    assert read(tmp_path, data).profile != before.profile


def test_filtered_project_selection_changes_profile(tmp_path):
    data = report()
    config = data["config"]
    config["projects"].append({"id": "firefox", "name": "firefox", "repeatEach": 1})
    config["filteredProjects"] = [{"name": ""}, {"name": "firefox"}]
    all_projects = read(tmp_path, data)
    config["filteredProjects"] = [{"name": ""}]
    assert read(tmp_path, data).profile != all_projects.profile


@pytest.mark.parametrize(
    ("expected", "status", "attempts", "outcome"),
    [
        ("passed", "expected", ["skipped", "passed"], "passed"),
        ("passed", "expected", ["passed", "passed"], "passed"),
        ("passed", "unexpected", ["failed", "failed"], "failed"),
        ("passed", "unexpected", ["failed", "timedOut"], "timedOut"),
        ("passed", "flaky", ["failed", "passed"], "flaky"),
        ("skipped", "skipped", ["skipped"], "skipped"),
        ("failed", "expected", ["failed"], "xfailed"),
        ("failed", "unexpected", ["passed"], "xpassed"),
    ],
)
def test_one_outcome_per_test(tmp_path, expected, status, attempts, outcome):
    result = read(tmp_path, report(expected, status, attempts))
    assert list(result.cases.values()) == [outcome]
    assert result.attempts == len(attempts)
    assert result.shard is None


def test_plan_requires_unsharded_list_without_attempts(tmp_path):
    data = report(status="skipped", attempts=())
    data["config"]["argv"] = ["test", "--list"]
    plan = read(tmp_path, data, plan=True)
    assert list(plan.cases.values()) == ["planned"]
    assert plan.attempts == 0
    with pytest.raises(ValueError):
        read(tmp_path, data)
    with pytest.raises(ValueError):
        read(tmp_path, report(), plan=True)
    data["config"]["shard"] = {"current": 1, "total": 2}
    with pytest.raises(ValueError):
        read(tmp_path, data, plan=True)


def test_only_native_execution_shards_can_be_empty(tmp_path):
    data = report()
    data["suites"] = []
    data["stats"]["expected"] = 0
    for plan in (True, False):
        with pytest.raises(ValueError):
            read(tmp_path, data, plan=plan)
    data["config"]["shard"] = {"current": 2, "total": 2}
    empty = read(tmp_path, data)
    assert empty.shard == (2, 2)
    assert empty.cases == {}
    assert empty.attempts == 0
    data["config"]["argv"] = ["test", "--list", "--shard=2/2"]
    with pytest.raises(ValueError):
        read(tmp_path, data)


def test_json_only_failures_hides_tests_even_from_stats(tmp_path):
    data = report("passed", "unexpected", ["failed"])
    data["config"]["reporter"] = [["json", {"onlyFailures": True}]]
    with pytest.raises(ValueError, match="onlyFailures"):
        read(tmp_path, data)
    data["config"]["reporter"] = [["json"], ["html", {"onlyFailures": True}]]
    assert list(read(tmp_path, data).cases.values()) == ["failed"]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("errors", [{"message": "PRIVATE"}]),
        ("stats.expected", True),
        ("stats.flaky", 1),
        ("config.version", ""),
        ("config.projects.0.repeatEach", 2),
        ("config.filteredProjects", [{"name": "unknown"}]),
        ("config.shard", {"current": True, "total": 1}),
        ("config.shard", {"current": 2, "total": 1}),
        ("suites.0.file", None),
        ("suites.0.suites", [{}]),
        ("suites.0.specs.0.tests", []),
        ("suites.0.specs.0.title", "\udfff"),
        ("suites.0.specs.0.tests.0.results", []),
        ("suites.0.specs.0.tests.0.results.0.retry", 1),
        ("suites.0.specs.0.tests.0.results.0.status", "interrupted"),
        ("suites.0.specs.0.tests.0.results.0.status", "failed"),
        ("suites.0.specs.0.tests.0.status", []),
        ("suites.0.specs.0.tests.0.projectId", "PRIVATE"),
        ("suites.0.specs.0.tests.0.projectName", "PRIVATE"),
    ],
)
def test_incomplete_or_malformed_report(tmp_path, field, value):
    data = report()
    data["suites"][0]["specs"][0]["title"] = "PRIVATE"
    container = data
    *keys, key = field.split(".")
    for item in keys:
        container = container[int(item) if item.isdigit() else item]
    container[key] = value
    with pytest.raises(ValueError) as error:
        read(tmp_path, data)
    assert "PRIVATE" not in str(error.value)


def test_reject_ambiguous_duplicates_and_unrun_serial_tests(tmp_path):
    data = report()
    data["suites"] *= 2
    data["stats"]["expected"] = 2
    with pytest.raises(ValueError):
        read(tmp_path, data)
    with pytest.raises(ValueError):
        read(tmp_path, report("passed", "skipped", ["skipped"]))


def test_file_errors(tmp_path):
    path = tmp_path / "report.json"
    with pytest.raises(OSError):
        read_playwright(tmp_path)
    with pytest.raises(OSError):
        read_playwright(path)
    for content in (b'{"config": 1, "config": 2}', b"\xff"):
        path.write_bytes(content)
        with pytest.raises(ValueError):
            read_playwright(path)


def test_duplicate_project_id_in_selection(tmp_path):
    data = report()
    config = data["config"]
    config["projects"].append({"id": "second", "name": "", "repeatEach": 1})
    config["filteredProjects"] = [{"name": "", "__projectId": ""}] * 2
    with pytest.raises(ValueError):
        read(tmp_path, data)
