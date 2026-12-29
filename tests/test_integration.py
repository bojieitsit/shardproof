import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import sysconfig
from pathlib import Path

import pytest

CASES = """\
import pytest

@pytest.mark.parametrize("value", ["a", "b", "c", "d"])
def test_case(value):
    assert value
"""

OUTCOMES = """\
import pytest

@pytest.fixture
def broken():
    raise RuntimeError("setup failed")

@pytest.fixture
def bad_cleanup():
    yield
    raise RuntimeError("teardown failed")

def test_setup(broken):
    pass

def test_teardown(bad_cleanup):
    pass

@pytest.mark.skip(reason="unavailable")
def test_skip():
    pass

@pytest.mark.xfail(reason="known issue")
def test_xfail():
    assert False

@pytest.mark.xfail(reason="fixed issue", strict=False)
def test_xpass():
    pass

def test_failure():
    assert False
"""


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("PATH", sysconfig.get_path("scripts"), prepend=os.pathsep)
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    monkeypatch.delenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", raising=False)
    return tmp_path


def run(project: Path, *args: str, code: int = 0) -> str:
    result = subprocess.run(
        args,
        cwd=project,
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=60,
    )
    assert result.returncode == code, f"{args}\n{result.stdout}"
    return result.stdout


def test_playwright_list_checks_the_scheduled_jobs(project: Path) -> None:
    reports = Path(__file__).resolve().parents[1] / "examples/playwright/reports"
    args = (
        "shardproof",
        "playwright",
        "--plan",
        str(reports / "list.json"),
        "--shards",
        "2",
        "--json",
        "selection.json",
        "--markdown",
        "summary.md",
    )
    for i in (1, 2):
        data = json.loads((reports / f"list-{i}.json").read_text(encoding="utf-8"))
        data["config"]["shard"]["total"] = 6
        data["config"]["argv"][-1] = f"--shard={i}/6"
        if i == 2:
            data["suites"] = []
            data["stats"]["skipped"] = 0
        (project / f"job-{i}.json").write_text(json.dumps(data), encoding="utf-8")

    run(project, *args, "--lists", "job-*.json")
    run(project, *args, "--list", "job-2.json", "job-1.json", "--strict", code=1)
    detail = project / "selection.json"
    result = json.loads(detail.read_text(encoding="utf-8"))
    assert result["format"] == "shardproof.playwright.selection.v1"
    assert result["status"] == "mismatch"
    assert result["expected"] == 10 and result["unique"] == 5
    assert result["unscheduled_shards"] == [3, 4, 5, 6]
    assert ["webkit", "cart.spec.js", "offers a refund"] in result["unselected"]
    assert "outcomes" not in result and "recorded" not in result
    table = (project / "summary.md").read_text(encoding="utf-8")
    assert "Playwright selection: MISMATCH" in table
    assert "offers a refund" not in table and "Recorded attempts" not in table

    run(project, *args, "--lists", "job-1.json", code=2)
    assert json.loads(detail.read_text(encoding="utf-8"))["unselected"] is None
    run(project, *args, "--lists", str(reports / "list-*.json"), "--strict")
    assert json.loads(detail.read_text(encoding="utf-8"))["status"] == "passed"


def test_playwright_shard_after_separator(project: Path) -> None:
    plan = Path(__file__).resolve().parents[1] / "examples/playwright/reports/list.json"
    data = json.loads(plan.read_text(encoding="utf-8"))
    for i in (1, 2):
        data["config"]["argv"] = [
            "test",
            "--list",
            "--reporter=json",
            "--",
            f"--shard={i}/2",
            "private-file",
        ]
        (project / f"job-{i}.json").write_text(json.dumps(data), encoding="utf-8")
    run(
        project,
        "shardproof",
        "playwright",
        "--plan",
        str(plan),
        "--shards",
        "2",
        "--lists",
        "job-*.json",
        "--json",
        "selection.json",
        "--summary-only",
        code=2,
    )
    detail = (project / "selection.json").read_text(encoding="utf-8")
    result = json.loads(detail)
    assert result["status"] == "incomplete"
    assert result["unique"] is result["duplicates"] is result["unselected"] is None
    assert len(result["errors"]) == 2
    assert all("--shard after --" in error for error in result["errors"])
    assert "private-file" not in detail


def test_diff_two_green_single_job_runs(project: Path) -> None:
    source = project / "test_cart.py"
    source.write_text(
        "def test_pay(): pass\ndef test_refund(): pass\n", encoding="utf-8"
    )
    run(project, "pytest", "-q", "--junitxml=base.xml")
    source.write_text(
        "import pytest\n@pytest.mark.skip(reason='offline')\ndef test_pay(): pass\n"
        "def test_search(): pass\ndef test_sort(): pass\n",
        encoding="utf-8",
    )
    run(project, "pytest", "-q", "--junitxml=current.xml")
    run(
        project,
        "shardproof",
        "diff",
        "junit",
        "--base=base.xml",
        "--current=current.xml",
        "--json=diff.json",
        "--strict",
        code=1,
    )
    result = json.loads((project / "diff.json").read_text(encoding="utf-8"))
    assert result["status"] == "mismatch"
    assert result["base_unique"] == 2 and result["current_unique"] == 3
    assert result["missing"] == [{"classname": "test_cart", "name": "test_refund"}]
    assert result["newly_skipped"] == [{"classname": "test_cart", "name": "test_pay"}]
    assert [item["name"] for item in result["added"]] == ["test_search", "test_sort"]


def collect(project: Path, source: str = CASES, shards: int = 2) -> None:
    (project / "test_cases.py").write_text(source, encoding="utf-8")
    run(project, "shardproof", "collect", "--output=plan.json", f"--shards={shards}")


def record(project: Path, shard: int, *args: str, code: int = 0) -> str:
    report = f"shard-{shard}.json"
    run(
        project,
        "pytest",
        "-q",
        "--shardproof-manifest=plan.json",
        f"--shardproof-output={report}",
        f"--shardproof-shard={shard}",
        *args,
        code=code,
    )
    return report


def run_verify(
    project: Path, *reports: str, code: int = 0, strict: bool = True
) -> None:
    options = ["--strict"] if strict else []
    run(
        project,
        "shardproof",
        "verify",
        "--manifest=plan.json",
        "--reports",
        *reports,
        *options,
        "--json=summary.json",
        "--markdown=summary.md",
        code=code,
    )


def verify(project: Path, *reports: str, code: int = 0, strict: bool = True) -> dict:
    run_verify(project, *reports, code=code, strict=strict)
    assert (project / "summary.md").read_text(encoding="utf-8").strip()
    return json.loads((project / "summary.json").read_text(encoding="utf-8"))


def test_junit_audits_uninstrumented_pytest_jobs(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    (project / "test_cases.py").write_text(CASES, encoding="utf-8")
    for report, keys in [("first", ("a", "b")), ("second", ("b", "c"))]:
        run(
            project,
            "pytest",
            "-q",
            f"--junitxml={report}.xml",
            *(f"test_cases.py::test_case[{key}]" for key in keys),
        )
    run(
        project,
        "shardproof",
        "junit",
        "--reports",
        "first.xml",
        "--reports",
        "second.xml",
        "--shards=2",
        "--json=summary.json",
        "--strict",
        code=1,
    )
    summary = json.loads((project / "summary.json").read_text(encoding="utf-8"))
    assert summary["recorded"] == 4 and summary["unique"] == 3
    assert summary["missing"] is None
    assert summary["duplicates"] == [
        {"classname": "test_cases", "name": "test_case[b]", "shards": [1, 2]}
    ]


def test_junit_compares_real_pytest_collection_without_plugins(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    monkeypatch.setenv("PYTHONIOENCODING", "utf-8")
    suite = project / "tests"
    suite.mkdir()
    (suite / "test_cart.py").write_text(
        """
import pytest

class TestCart:
    @pytest.mark.parametrize("region", ["us::east", "eu::west"])
    def test_total(self, region):
        assert region
""",
        encoding="utf-8",
    )
    command = (sys.executable, "-m", "pytest", "-q", "--color=no")
    collection = subprocess.check_output(
        [*command, "--collect-only"], cwd=project, timeout=60
    )
    (project / "collected.txt").write_bytes(collection)
    check = (
        "shardproof",
        "junit",
        "--pytest-collection=collected.txt",
        "--shards=2",
        "--reports",
        "a.xml",
        "b.xml",
        "--strict",
        "--json=summary.json",
    )
    run(project, *command, "-k", "east", "--junitxml=a.xml")
    run(project, *command, "-k", "east", "--junitxml=b.xml")
    run(project, *check, code=1)
    summary = json.loads((project / "summary.json").read_text(encoding="utf-8"))
    assert summary["expected"] == summary["recorded"] == 2
    assert summary["missing"] == ["tests/test_cart.py::TestCart::test_total[eu::west]"]
    assert summary["duplicates"] == [
        {
            "classname": "tests.test_cart.TestCart",
            "name": "test_total[us::east]",
            "shards": [1, 2],
        }
    ]

    run(project, *command, "-k", "west", "--junitxml=b.xml")
    run(project, *check)
    fixed = json.loads((project / "summary.json").read_text(encoding="utf-8"))
    assert fixed["status"] == "passed"
    assert fixed["missing"] == fixed["duplicates"] == fixed["unexpected"] == []


def test_junit_count_plans_group_actual_pytest_selections(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GITHUB_SHA", "a" * 40)
    (project / "test_cases.py").write_text(
        CASES.replace('"a", "b"', '"private_first", "private_second"'), encoding="utf-8"
    )
    command = (sys.executable, "-m", "pytest", "-q", "-m", "not secret_marker")
    for label, selection, count in (("few", "private_", 2), ("all", "test_case", 4)):
        plan = project / f"{label}.plan.json"
        args = (*command, "-k", selection)
        run(project, *args, "--collect-only", f"--shardproof-count-plan={plan.name}")
        data = json.loads(plan.read_text(encoding="utf-8"))
        assert data["format"] == "shardproof.junit.plan.v1"
        assert data["expected"] == count and "tests" not in data
        assert data["context"]["keywords"] == selection
        assert data["context"]["markers"] == "not secret_marker"
        for shard in (1, 2):
            report = project / f"{label}-{shard}.xml"
            run(
                project,
                *args,
                "--splits=2",
                f"--group={shard}",
                f"--junitxml={report.name}",
                "--shardproof-sidecar",
            )
            path = project / f"{report.name}.json"
            sidecar = json.loads(path.read_text(encoding="utf-8"))
            assert sidecar["format"] == "shardproof.junit.sidecar.v1"
            assert sidecar["context"] == data["context"]
            assert sidecar["shard"] == shard and sidecar["shards"] == 2
            assert (
                sidecar["xml_sha256"] == hashlib.sha256(report.read_bytes()).hexdigest()
            )

    check = (
        "shardproof",
        "junit",
        "--count-plans",
        "*.plan.json",
        "--shards=2",
        "--reports",
        "*.xml",
        "--summary-only",
        "--strict",
        "--json=summary.json",
        "--markdown=summary.md",
    )
    output = run(project, *check)
    result = json.loads((project / "summary.json").read_text(encoding="utf-8"))
    assert result["format"] == "shardproof.junit.groups.v1"
    assert result["status"] == "passed"
    assert sorted(group["expected"] for group in result["groups"]) == [2, 4]
    for group in result["groups"]:
        assert group["unique"] == group["expected"] and group["count_delta"] == 0
        assert group["missing"] is group["unexpected"] is None
    output += (project / "summary.md").read_text(encoding="utf-8")
    run(
        project,
        *command,
        "-k",
        "private_ and not secret_filter",
        "--splits=2",
        "--group=1",
        "--junitxml=few-1.xml",
        "--shardproof-sidecar",
    )
    output += run(project, *check, code=2)
    assert (
        json.loads((project / "summary.json").read_text(encoding="utf-8"))["status"]
        == "incomplete"
    )
    output += (project / "summary.md").read_text(encoding="utf-8")
    assert "secret_" not in output and "private_" not in output


def test_junit_count_plan_requires_unsplit_collection_and_safe_output(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GITHUB_SHA", "b" * 40)
    (project / "test_cases.py").write_text(CASES, encoding="utf-8")
    args = ("pytest", "--collect-only", "--shardproof-count-plan=plan.json")
    run(project, *args, "--splits=2", "--group=1", code=4)
    plan = project / "plan.json"
    assert not plan.exists()
    plan.write_text("unrelated file", encoding="utf-8")
    run(project, *args, code=4)
    assert plan.read_text(encoding="utf-8") == "unrelated file"


def test_junit_sidecar_preserves_failures_and_unrelated_files(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GITHUB_SHA", "c" * 40)
    (project / "test_cases.py").write_text(
        "def test_failed(): assert False\n", encoding="utf-8"
    )
    args = (
        "pytest",
        "--shardproof-sidecar",
        "--shardproof-shard=1",
        "--junitxml=a.xml",
    )
    run(project, *args, code=1)
    path = project / "a.xml.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["shard"] == 1 and data["shards"] is None
    path.write_text('{"owner":"another tool"}', encoding="utf-8")
    run(project, *args, code=4)
    assert path.read_text(encoding="utf-8") == '{"owner":"another tool"}'


def test_split_with_xdist_counts_each_parameter_once(project: Path) -> None:
    collect(project)
    for shard in (1, 2):
        record(project, shard, "--splits", "2", "--group", str(shard), "-n", "2")
    summary = verify(project, "shard-*.json")
    assert summary["status"] == "passed"
    assert summary["outcomes"]["passed"] == 4
    assert summary["missing"] == []
    assert summary["duplicates"] == {}


def test_repeated_reports_cannot_hide_an_unmatched_glob(project: Path) -> None:
    collect(project)
    first = record(project, 1, "--splits=2", "--group=1")
    second = record(project, 2, "--splits=2", "--group=2")
    summary = verify(project, "lost-*.json", "--reports", first, second, code=2)
    assert summary["status"] == "incomplete"
    assert summary["errors"] == ["No report matching 'lost-*.json'"]
    assert summary["missing"] == []
    assert verify(project, first, "--reports", second)["status"] == "passed"


def test_loadgroup_preserves_ids_and_detects_overlap(project: Path) -> None:
    collect(
        project,
        """
import pytest

@pytest.mark.xdist_group(name="db")
@pytest.mark.xdist_group("local")
@pytest.mark.parametrize("name", ["first@second", "next"])
def test_user(name):
    assert name

@pytest.mark.xdist_group("net")
def test_network(): pass

def test_other(): pass
""",
    )
    workers = ("-n", "2", "--dist=loadgroup")
    first = record(project, 1, *workers, "--splits=2", "--group=1")
    second = record(project, 2, *workers, "--splits=2", "--group=2")
    assert verify(project, first, second)["status"] == "passed"
    duplicate = "test_cases.py::test_user[first@second]"
    record(project, 2, *workers, duplicate, "test_cases.py::test_other")
    summary = verify(project, first, second, code=1)
    assert summary["duplicates"] == {duplicate: [1, 2]}
    assert summary["missing"] == ["test_cases.py::test_network"]
    assert summary["unexpected"] == []


requires_subtests = pytest.mark.skipif(
    pytest.version_tuple < (9,) and importlib.util.find_spec("pytest_subtests") is None,
    reason="Requires pytest 9 or pytest-subtests",
)


@requires_subtests
@pytest.mark.parametrize("workers", [(), ("-n", "2")], ids=["serial", "xdist"])
def test_subtests_belong_to_their_parent_attempt(project: Path, workers: tuple) -> None:
    collect(
        project,
        """
import unittest

import pytest


def test_ok(subtests):
    with subtests.test():
        assert True
    with subtests.test():
        pytest.skip("optional")


def test_failure(subtests):
    with subtests.test():
        assert False
    with subtests.test():
        assert True


class TestNumbers(unittest.TestCase):
    def test_even(self):
        for n in (2, 3, 5):
            with self.subTest(n=n):
                self.assertEqual(n % 2, 0)
""",
        shards=1,
    )
    report = record(project, 1, *workers, code=1)
    summary = verify(project, report)
    assert summary["status"] == "passed"
    assert summary["recorded"] == summary["unique"] == 3
    assert summary["outcomes"] == {"passed": 1, "failed": 2}


@requires_subtests
def test_subtest_failures_in_fixtures(project: Path) -> None:
    collect(
        project,
        """
import pytest


@pytest.fixture
def broken(subtests):
    with subtests.test():
        assert False
    raise RuntimeError("setup failed")


@pytest.fixture
def cleanup(subtests):
    yield
    with subtests.test():
        assert False


def test_setup(broken):
    pass


def test_teardown(cleanup):
    pass
""",
        shards=1,
    )
    report = record(project, 1, code=1)
    summary = verify(project, report)
    assert summary["recorded"] == 2
    assert summary["outcomes"] == {"setup_error": 1, "passed": 1, "teardown_error": 1}


def test_green_jobs_can_hide_a_missing_and_a_duplicate_case(project: Path) -> None:
    collect(project)
    a, b, c, d = [f"test_cases.py::test_case[{value}]" for value in "abcd"]
    first = record(project, 1, a, b)
    second = record(project, 2, b, d)
    warning = verify(project, first, second, strict=False)
    assert warning["status"] == "mismatch"
    summary = verify(project, first, second, code=1)
    assert summary["status"] == "mismatch"
    assert summary["missing"] == [c]
    assert summary["duplicates"] == {b: [1, 2]}


def test_missing_shard_is_incomplete_despite_full_coverage(project: Path) -> None:
    collect(project)
    first = record(project, 1)
    summary = verify(project, first, code=2)
    assert summary["status"] == "incomplete"


def test_nonpassing_outcomes_are_recorded_and_pytest_still_fails(project: Path) -> None:
    collect(project, OUTCOMES, shards=1)
    first = record(project, 1, code=1)
    summary = verify(project, first)
    assert summary["missing"] == []
    for outcome in (
        "skipped",
        "xfailed",
        "xpassed",
        "setup_error",
        "teardown_error",
        "failed",
    ):
        assert summary["outcomes"][outcome] == 1


def test_collect_applies_selection_and_rejects_split_collection(project: Path) -> None:
    collect(project)
    run(
        project,
        "shardproof",
        "collect",
        "--shards=1",
        "--output=plan.json",
        "--",
        "-W",
        "error",
        "-k",
        "case[a]",
    )
    manifest = json.loads((project / "plan.json").read_text(encoding="utf-8"))
    assert manifest["tests"] == ["test_cases.py::test_case[a]"]
    run(
        project,
        "shardproof",
        "collect",
        "--shards=2",
        "--output=plan.json",
        "--",
        "--splits=2",
        "--group=1",
        code=2,
    )
    assert not (project / "plan.json").exists()


def test_stale_report_cannot_satisfy_new_collection(project: Path) -> None:
    collect(project, shards=1)
    first = record(project, 1)
    collect(project, shards=1)
    result = verify(project, first, code=2, strict=False)
    assert result["status"] == "incomplete"
    assert result["missing"] == []


def test_reject_restored_bundle_from_previous_attempt(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GITHUB_RUN_ID", "56789")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "1")
    collect(project, shards=1)
    first = record(project, 1)
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "2")
    result = verify(project, first, code=2)
    assert any("GITHUB_RUN_ATTEMPT" in issue for issue in result["errors"])
    record(project, 1, code=4)
    assert not (project / first).exists()


def test_fail_fast_is_incomplete(project: Path) -> None:
    collect(project, "def test_fail(): assert False\ndef test_more(): pass\n", shards=1)
    first = record(project, 1, "-x", code=1)
    result = verify(project, first, code=2)
    assert result["status"] == "incomplete"
    assert result["missing"] == []


@pytest.mark.parametrize("code", [0, 1])
def test_early_exit_is_incomplete_even_with_full_coverage(
    project: Path, code: int
) -> None:
    collect(
        project,
        f"""
import pytest

def test_start(): pass

@pytest.fixture
def offline(request):
    if request.config.getoption("shardproof_shard") == 1:
        pytest.exit("offline", returncode={code})

def test_offline(offline): pass
def test_end(): pass
""",
    )
    first = record(project, 1, code=code)
    second = record(project, 2, "-k", "end or offline")
    summary = verify(project, first, second, code=2, strict=False)
    assert summary["status"] == "incomplete"
    assert summary["missing"] == []


def test_interrupted_collection_cannot_produce_a_plan(project: Path) -> None:
    collect(project, shards=1)
    (project / "conftest.py").write_text(
        "import pytest\n\ndef pytest_collection_modifyitems(items):\n"
        "    pytest.exit('offline', returncode=0)\n",
        encoding="utf-8",
    )
    run(project, "shardproof", "collect", "--shards=1", "--output=plan.json", code=2)
    assert not (project / "plan.json").exists()


def test_mismatched_shard_numbers_are_rejected(project: Path) -> None:
    collect(project)
    record(project, 1, "--splits=2", "--group=2", code=4)
    assert not (project / "shard-1.json").exists()


def test_reject_truncated_report(project: Path) -> None:
    collect(project, shards=1)
    (project / "broken.json").write_text('{"schema":1,', encoding="utf-8")
    result = verify(project, "broken.json", code=2)
    assert result["status"] == "incomplete"
    assert result["missing"] == []


def test_unrelated_file_cannot_be_used_as_report(project: Path) -> None:
    collect(project, shards=1)
    path = project / "shard-1.json"
    path.write_text("important data", encoding="utf-8")
    record(project, 1, code=4)
    assert path.read_text(encoding="utf-8") == "important data"


@pytest.mark.parametrize(
    ("name", "contents"),
    [
        ("summary.json", b'{"status":"passed","owner":"other tool"}'),
        ("summary.md", b"## Project notes\nKeep this text.\n"),
    ],
)
def test_verify_checks_both_outputs_before_writing(
    project: Path, name: str, contents: bytes
) -> None:
    collect(project, shards=1)
    report = record(project, 1)
    target = project / name
    target.write_bytes(contents)
    run_verify(project, report, code=2)
    assert target.read_bytes() == contents
    assert list(project.glob("summary.*")) == [target]


def test_summary_cannot_alias_plan_on_case_insensitive_volume(project: Path) -> None:
    collect(project, shards=1)
    plan = project / "plan.json"
    alias = project / "PLAN.json"
    if not alias.exists() or not alias.samefile(plan):
        pytest.skip("This volume is case-sensitive")
    report = record(project, 1)
    original = plan.read_bytes()
    run(
        project,
        "shardproof",
        "verify",
        "--manifest=plan.json",
        "--reports",
        report,
        "--json=PLAN.json",
        code=2,
    )
    assert plan.read_bytes() == original


def test_session_finish_chdir_cannot_redirect_artifacts(project: Path) -> None:
    other = project / "other"
    other.mkdir()
    destinations = [other / "plan.json", other / "shard-1.json"]
    for path in destinations:
        path.write_bytes(b"Keep this file")
    (project / "conftest.py").write_text(
        "import os\n\ndef pytest_sessionfinish(session, exitstatus):\n"
        "    os.chdir('other')\n",
        encoding="utf-8",
    )
    collect(project, shards=1)
    assert (project / "plan.json").is_file()
    report = record(project, 1)
    assert verify(project, report)["status"] == "passed"
    for path in destinations:
        assert path.read_bytes() == b"Keep this file"


def test_missing_plan_cannot_leave_successful_summaries(project: Path) -> None:
    collect(project, shards=1)
    report = record(project, 1)
    assert verify(project, report)["status"] == "passed"
    (project / "plan.json").unlink()
    run_verify(project, report, code=2)
    result = project / "summary.json"
    if result.exists():
        assert json.loads(result.read_text(encoding="utf-8"))["status"] == "incomplete"
    summary = project / "summary.md"
    if summary.exists():
        assert "INCOMPLETE" in summary.read_text(encoding="utf-8")


def test_collect_only_cannot_reuse_previous_successful_report(project: Path) -> None:
    collect(project, shards=1)
    report = record(project, 1)
    assert verify(project, report)["status"] == "passed"
    record(project, 1, "--co", code=4)
    assert verify(project, report, code=2)["status"] == "incomplete"


def test_module_entry_point_can_import_from_project_root(project: Path) -> None:
    suite = project / "tests"
    suite.mkdir()
    (project / "pytest.ini").write_text(
        "[pytest]\naddopts = --import-mode=importlib\n", encoding="utf-8"
    )
    (project / "appconfig.py").write_text('MODE = "unit"\n', encoding="utf-8")
    (suite / "test_app.py").write_text(
        'from appconfig import MODE\n\ndef test_import(): assert MODE == "unit"\n',
        encoding="utf-8",
    )
    run(
        project,
        sys.executable,
        "-m",
        "pytest_shardproof",
        "collect",
        "--shards=1",
        "--output=plan.json",
    )
    run(
        project,
        sys.executable,
        "-m",
        "pytest",
        "--shardproof-manifest=plan.json",
        "--shardproof-output=report.json",
        "--shardproof-shard=1",
    )
    assert verify(project, "report.json")["unique"] == 1


def test_installed_demo_is_isolated(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PYTEST_ADDOPTS", "--invalid-option")
    monkeypatch.setenv("PYTEST_PLUGINS", "missing_plugin")
    sentinel = project / "test_local.py"
    sentinel.write_text("raise RuntimeError('unrelated suite')", encoding="utf-8")
    run(project, "shardproof", "demo")
    assert list(project.iterdir()) == [sentinel]


def test_output_alias_via_hardlink_cannot_replace_input(project: Path) -> None:
    collect(project, shards=1)
    report = record(project, 1)
    summary = project / "summary.json"
    summary.hardlink_to(project / report)
    run_verify(project, report, code=2)
    assert summary.samefile(project / report)
    assert not (project / "summary.md").exists()


def test_playwright_shards_and_filtered_run(project: Path) -> None:
    reports = Path(__file__).resolve().parents[1] / "examples/playwright/reports"
    run(
        project,
        "shardproof",
        "playwright",
        "--plan",
        str(reports / "list.json"),
        "--shards",
        "2",
        "--reports",
        str(reports / "second.json"),
        str(reports / "first.json"),
        "--strict",
        "--json=summary.json",
    )
    summary = json.loads((project / "summary.json").read_text())
    assert summary["status"] == "passed"
    assert summary["unique"] == summary["expected"] == 10
    assert summary["recorded"] == 12
    assert summary["repeats"] == summary["duplicates"] == {}
    assert summary["outcomes"] == {"passed": 6, "skipped": 2, "flaky": 2}
    run(
        project,
        "shardproof",
        "diff",
        "playwright",
        "--base",
        str(reports / "base.json"),
        "--current",
        str(reports / "current.json"),
        "--strict",
        "--json=diff.json",
        code=1,
    )
    result = json.loads((project / "diff.json").read_text())
    assert result["missing"] == [
        [browser, "cart.spec.js", "offers a refund"]
        for browser in ("chromium", "webkit")
    ]
    assert result["newly_skipped"] == result["added"] == []
