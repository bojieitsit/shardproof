import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EXPORTS = ROOT / "examples" / "ios" / "exports"
PLAYWRIGHT = ROOT / "examples" / "playwright" / "reports"
PLAYWRIGHT_JOBS = {
    "playwright-plan": str(PLAYWRIGHT / "list.json"),
    "shards": "2",
    "results": f"{PLAYWRIGHT / 'first.json'}\n{PLAYWRIGHT / 'second.json'}",
}
PLAYWRIGHT_LISTS = {
    "playwright-plan": str(PLAYWRIGHT / "list.json"),
    "shards": "2",
    "playwright-lists": f"{PLAYWRIGHT / 'list-2.json'}\n{PLAYWRIGHT / 'list-1.json'}",
}
PLANS = {"base-plan": "Old Plan.xctestplan", "current-plan": "New Plan.xctestplan"}
RUNS = {
    "compare": "junit",
    "base-reports": str(ROOT / "examples/diff/base.xml"),
    "current-reports": str(ROOT / "examples/diff/current.xml"),
}


def run_action(
    tmp_path: Path, inputs: dict, status: str, code: int, counts: tuple | None = None
) -> tuple[str, str]:
    metadata = (ROOT / "action.yml").read_text(encoding="utf-8")
    script = textwrap.dedent(metadata.split("run: |", 1)[1]).strip()
    start = "python3 -IBS - <<'PY'\n"
    assert script.startswith(start) and script.endswith("\nPY")
    for name in ("outputs", "summary"):
        (tmp_path / name).write_text("", encoding="utf-8")
    env = {
        **os.environ,
        "GITHUB_ACTION_PATH": str(ROOT),
        "GITHUB_OUTPUT": str(tmp_path / "outputs"),
        "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
    }
    for key, default in {
        "plan": "",
        "playwright-plan": "",
        "playwright-lists": "",
        "shards": "",
        "results": "",
        "base-plan": "",
        "current-plan": "",
        "compare": "",
        "base-reports": "",
        "current-reports": "",
        "reports-per-run": "",
        "allow-count-mismatch": "false",
        "strict": "false",
        "summary-only": "true",
    }.items():
        name = key.upper().replace("-", "_")
        assert f"{name}: ${{{{ inputs.{key} }}}}" in metadata
        env[name] = inputs.get(key, default)
    result = subprocess.run(
        [sys.executable, "-IBS", "-"],
        input=script.removeprefix(start).removesuffix("\nPY"),
        cwd=tmp_path,
        env=env,
        check=False,
        text=True,
        capture_output=True,
        timeout=30,
    )
    log = result.stdout + result.stderr
    assert result.returncode == code, log
    assert "Traceback" not in log
    expected = [f"status={status}", f"exit-code={code}"]
    if counts:
        for key, value in zip(
            ("missing", "newly-skipped", "added"), counts, strict=True
        ):
            assert f"value: ${{{{ steps.verify.outputs.{key}-count }}}}" in metadata
            expected.append(f"{key}-count={value}")
    assert (tmp_path / "outputs").read_text(encoding="utf-8").splitlines() == expected
    return log, (tmp_path / "summary").read_text(encoding="utf-8")


@pytest.mark.parametrize("strict", [False, True])
def test_compare_single_job_runs(tmp_path, strict):
    inputs = {**RUNS, "strict": str(strict).lower()}
    log, summary = run_action(tmp_path, inputs, "mismatch", int(strict), (1, 1, 2))
    assert ("::warning::" in log) == (not strict)
    assert "| Missing | 1 |" in summary and "| Newly skipped | 1 |" in summary
    assert "| Added | 2 |" in summary and "MISMATCH (JUnit)" in summary
    assert "testRefund" not in summary + log and "Cart" not in summary + log


def test_compare_xcode_exports(tmp_path):
    inputs = {
        "compare": "xcode",
        "base-reports": str(EXPORTS / "shipping.json"),
        "current-reports": str(EXPORTS / "drift.json"),
        "strict": "true",
        "summary-only": "false",
    }
    log, summary = run_action(tmp_path, inputs, "mismatch", 1, (1, 0, 1))
    assert "ShippingTests/threshold()" in log
    assert "MISMATCH (Xcode)" in summary and "ShippingTests" not in summary


@pytest.mark.parametrize("details", [False, True])
def test_compare_playwright_reports(tmp_path, details):
    inputs = {
        "compare": "playwright",
        "base-reports": str(PLAYWRIGHT / "base.json"),
        "current-reports": str(PLAYWRIGHT / "current.json"),
        "summary-only": str(not details).lower(),
    }
    log, summary = run_action(tmp_path, inputs, "mismatch", 0, (2, 0, 0))
    assert "MISMATCH (Playwright)" in summary and "| Missing | 2 |" in summary
    assert "::warning::" in log
    assert ("offers a refund" in log) == details
    assert "offers a refund" not in summary and "cart.spec.js" not in summary


def test_playwright_list_cannot_replace_a_run(tmp_path):
    inputs = {
        "compare": "playwright",
        "base-reports": str(PLAYWRIGHT / "base.json"),
        "current-reports": str(PLAYWRIGHT / "list.json"),
    }
    log, summary = run_action(tmp_path, inputs, "incomplete", 2, ("unknown",) * 3)
    assert "INCOMPLETE (Playwright)" in summary
    assert "| Missing | unknown |" in summary and "cart.spec.js" not in log + summary


def test_compared_reports_allow_spaces_and_job_moves(tmp_path):
    for label, src in (
        ("Main 1", "base"),
        ("PR 2", "base"),
        ("Main 2", "current"),
        ("PR 1", "current"),
    ):
        (tmp_path / f"{label}.xml").write_bytes(
            (ROOT / f"examples/diff/{src}.xml").read_bytes()
        )
    inputs = {
        "compare": "junit",
        "base-reports": "Main 1.xml\r\nMain 2.xml\r\n",
        "current-reports": "PR 1.xml\nPR 2.xml",
        "reports-per-run": "2",
    }
    log, summary = run_action(tmp_path, inputs, "passed", 0, (0, 0, 0))
    assert "PASSED" in summary and "::warning::" not in log


@pytest.mark.parametrize(
    "options",
    [
        {"current-reports": "missing.xml"},
        {"base-reports": RUNS["current-reports"]},
        {"reports-per-run": "2"},
    ],
)
def test_incomplete_diff_never_returns_zero_missing(tmp_path, options):
    _, summary = run_action(
        tmp_path, {**RUNS, **options}, "incomplete", 2, ("unknown",) * 3
    )
    assert "INCOMPLETE" in summary and "| Missing | unknown |" in summary


def test_counter_discrepancy_requires_explicit_opt_in(tmp_path):
    path = tmp_path / "unusual.xml"
    text = Path(RUNS["current-reports"]).read_text(encoding="utf-8")
    path.write_text(text.replace('tests="4"', 'tests="7"'), encoding="utf-8")
    inputs = {**RUNS, "current-reports": str(path)}
    run_action(tmp_path, inputs, "incomplete", 2, ("unknown",) * 3)
    inputs["allow-count-mismatch"] = "true"
    log, summary = run_action(tmp_path, inputs, "mismatch", 0, (1, 1, 2))
    assert "WARNING" in log and "Suite counts" in summary


def write_plan(path: Path, *selectors: str) -> None:
    target = {
        "target": {
            "containerPath": "container:Cart.xcodeproj",
            "identifier": "target-id",
            "name": "CartTests",
        },
        "selectedTests": list(selectors),
    }
    path.write_text(
        json.dumps({"version": 1, "testTargets": [target]}), encoding="utf-8"
    )


@pytest.mark.parametrize(
    ("options", "code", "visible"),
    [({}, 0, False), ({"strict": "true", "summary-only": "false"}, 1, True)],
)
def test_action_flags_removed_selectors(
    tmp_path: Path, options: dict, code: int, visible: bool
) -> None:
    write_plan(tmp_path / PLANS["base-plan"], "Cart/testAdd()", "Cart/testRemove()")
    write_plan(tmp_path / PLANS["current-plan"], "Cart/testAdd()")
    log, summary = run_action(tmp_path, {**PLANS, **options}, "mismatch", code)
    assert ("::warning::" in log) == (code == 0)
    assert ("testRemove" in log) == visible
    assert "MISMATCH" in summary and "Cart" not in summary
    if visible:
        token = log.split("::stop-commands::")[1].splitlines()[0]
        assert token and log.index("testRemove") < log.index(f"::{token}::")


def test_action_allows_additions(tmp_path: Path) -> None:
    write_plan(tmp_path / PLANS["base-plan"], "Cart/testAdd()")
    write_plan(tmp_path / PLANS["current-plan"], "Cart/testAdd()", "Cart/testRemove()")
    log, summary = run_action(tmp_path, {**PLANS, "strict": "true"}, "passed", 0)
    assert "::warning::" not in log
    assert "PASSED" in summary and "Cart" not in summary + log


def test_action_cannot_compare_exclusions(tmp_path: Path) -> None:
    write_plan(tmp_path / PLANS["base-plan"], "Cart/testAdd()")
    current = tmp_path / PLANS["current-plan"]
    write_plan(current, "Cart/testRemove()")
    plan = json.loads(current.read_text(encoding="utf-8"))
    target = plan["testTargets"][0]
    target["skippedTests"] = target.pop("selectedTests")
    current.write_text(json.dumps(plan), encoding="utf-8")
    log, summary = run_action(tmp_path, PLANS, "incomplete", 2)
    assert "INCOMPLETE" in summary and "Cart" not in summary + log


@pytest.mark.parametrize(
    "inputs",
    [
        {},
        {"base-plan": "Old.xctestplan"},
        {"current-plan": "New.xctestplan"},
        {**PLANS, "plan": "plan.json"},
        {**PLANS, "playwright-plan": "list.json"},
        {**PLANS, "shards": "2"},
        {**PLANS, "results": "one.json"},
        {**PLANS, "strict": "sometimes"},
        {**PLANS, "summary-only": "no"},
        {**PLANS, **RUNS},
        {**PLANS, "reports-per-run": "2"},
        {**RUNS, "compare": "unknown"},
        {**RUNS, "compare": ""},
        {**RUNS, "base-reports": "  "},
        {**RUNS, "current-reports": ""},
        {**RUNS, "shards": "2"},
        {**RUNS, "reports-per-run": "0"},
        {**RUNS, "reports-per-run": "1.5"},
        {**RUNS, "compare": "xcode", "allow-count-mismatch": "true"},
        {**RUNS, "compare": "playwright", "allow-count-mismatch": "true"},
        {**RUNS, "playwright-plan": "list.json"},
        {**PLAYWRIGHT_JOBS, "plan": "plan.json"},
        {**PLAYWRIGHT_JOBS, "allow-count-mismatch": "true"},
        {**PLAYWRIGHT_JOBS, "playwright-plan": "  "},
        {**PLAYWRIGHT_JOBS, "shards": ""},
        {**PLAYWRIGHT_JOBS, "results": ""},
        {**PLAYWRIGHT_LISTS, **PLAYWRIGHT_JOBS},
        {**PLAYWRIGHT_LISTS, **RUNS},
        {**PLAYWRIGHT_LISTS, **PLANS},
        {**PLAYWRIGHT_LISTS, "playwright-plan": "", "plan": "xcode.json"},
        {**PLAYWRIGHT_LISTS, "playwright-plan": ""},
        {**PLAYWRIGHT_LISTS, "shards": ""},
        {**PLAYWRIGHT_LISTS, "playwright-lists": "  "},
    ],
)
def test_action_requires_one_complete_mode(tmp_path: Path, inputs: dict) -> None:
    log, summary = run_action(tmp_path, inputs, "error", 2)
    assert "Shardproof:" in log and "could not start" in summary


@pytest.mark.parametrize(
    ("second", "status", "code"),
    [("shipping", "passed", 0), ("drift", "mismatch", 1)],
)
def test_action_verifies_job_results(
    tmp_path: Path, second: str, status: str, code: int
) -> None:
    inputs = {
        "plan": str(EXPORTS / "hierarchy.json"),
        "shards": "2",
        "results": f"{EXPORTS / 'cart.json'}\n{EXPORTS / (second + '.json')}\n",
        "strict": "true",
    }
    log, summary = run_action(tmp_path, inputs, status, code)
    assert status.upper() in summary and "CheckoutTests" not in summary + log


def test_action_verifies_playwright_shards(tmp_path):
    log, summary = run_action(tmp_path, PLAYWRIGHT_JOBS, "passed", 0)
    assert "Playwright outcomes" in log and "Playwright outcomes" in summary
    assert "| Unique tests | 10 |" in summary and "| Missing tests | 0 |" in summary
    assert "pytest" not in summary and "cart.spec.js" not in log + summary


def test_action_checks_playwright_selection_before_execution(tmp_path):
    log, summary = run_action(tmp_path, PLAYWRIGHT_LISTS, "passed", 0)
    assert "Playwright selection: PASSED" in summary
    assert "| Unique selected IDs | 10 |" in summary
    assert "Playwright outcomes" not in log + summary
    assert "cart.spec.js" not in log + summary and "::warning::" not in log


def test_action_explains_ignored_playwright_shard_without_printing_argv(tmp_path):
    job = json.loads((PLAYWRIGHT / "list.json").read_text(encoding="utf-8"))
    job["config"]["argv"] = ["test", "--list", "--", "--shard=1/2", "private-file"]
    (tmp_path / "job.json").write_text(json.dumps(job), encoding="utf-8")
    inputs = {
        **PLAYWRIGHT_LISTS,
        "playwright-lists": f"job.json\n{PLAYWRIGHT / 'list-2.json'}",
    }
    log, summary = run_action(tmp_path, inputs, "incomplete", 2)
    assert "--shard after --" in log and "remove the extra --" in log
    assert "| Unselected IDs | unknown |" in summary
    assert "private-file" not in log + summary and "cart.spec.js" not in log + summary


@pytest.mark.parametrize("strict", [False, True])
def test_action_detects_changed_playwright_selection_at_equal_counts(tmp_path, strict):
    report = json.loads((PLAYWRIGHT / "list-2.json").read_text(encoding="utf-8"))
    report["suites"][0]["specs"][0]["title"] = "checks a new discount"
    (tmp_path / "second job.json").write_text(json.dumps(report), encoding="utf-8")
    inputs = {
        **PLAYWRIGHT_LISTS,
        "playwright-lists": f"{PLAYWRIGHT / 'list-1.json'}\r\nsecond job.json\r\n",
        "strict": str(strict).lower(),
        "summary-only": str(not strict).lower(),
    }
    log, summary = run_action(tmp_path, inputs, "mismatch", int(strict))
    assert ("::warning::" in log) == (not strict)
    assert ("checks a new discount" in log) == strict
    assert "| Unselected IDs | 1 |" in summary and "| Unexpected IDs | 1 |" in summary
    assert "checks a new discount" not in summary and "cart.spec.js" not in summary


@pytest.mark.parametrize(
    "lists",
    [
        str(PLAYWRIGHT / "list-1.json"),
        f"{PLAYWRIGHT / 'list-1.json'}\n{PLAYWRIGHT / 'list-1.json'}",
        PLAYWRIGHT_JOBS["results"],
    ],
)
def test_action_requires_one_playwright_list_per_job(tmp_path, lists):
    inputs = {**PLAYWRIGHT_LISTS, "playwright-lists": lists}
    log, summary = run_action(tmp_path, inputs, "incomplete", 2)
    assert "| Unselected IDs | unknown |" in summary
    assert "INCOMPLETE" in summary and "cart.spec.js" not in log + summary


def test_action_requires_all_playwright_shards(tmp_path):
    inputs = {**PLAYWRIGHT_JOBS, "results": str(PLAYWRIGHT / "first.json")}
    log, summary = run_action(tmp_path, inputs, "incomplete", 2)
    assert "| Missing tests | unknown |" in summary
    assert "offers a refund" not in summary + log


def test_missing_playwright_plan_keeps_path_private(tmp_path):
    inputs = {**PLAYWRIGHT_JOBS, "playwright-plan": "private-folder/suite.json"}
    log, summary = run_action(tmp_path, inputs, "error", 2)
    assert "private-folder" not in log + summary


@pytest.mark.parametrize("strict", [False, True])
def test_action_handles_missing_playwright_tests(tmp_path, strict):
    report = json.loads((PLAYWRIGHT / "second.json").read_text(encoding="utf-8"))
    specs = report["suites"][0]["specs"]
    specs.remove(next(spec for spec in specs if spec["title"] == "offers a refund"))
    report["stats"]["expected"] -= 1
    (tmp_path / "second job.json").write_text(json.dumps(report), encoding="utf-8")
    inputs = {
        **PLAYWRIGHT_JOBS,
        "results": f"{PLAYWRIGHT / 'first.json'}\r\nsecond job.json\r\n",
        "strict": str(strict).lower(),
        "summary-only": str(not strict).lower(),
    }
    log, summary = run_action(tmp_path, inputs, "mismatch", int(strict))
    assert ("::warning::" in log) == (not strict)
    assert ("offers a refund" in log) == strict
    assert "| Missing tests | 1 |" in summary and "offers a refund" not in summary
