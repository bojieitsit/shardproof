import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EXPORTS = ROOT / "examples" / "ios" / "exports"
PLANS = {"base-plan": "Old Plan.xctestplan", "current-plan": "New Plan.xctestplan"}


def run_action(tmp_path: Path, inputs: dict, status: str, code: int) -> tuple[str, str]:
    metadata = (ROOT / "action.yml").read_text(encoding="utf-8")
    script = textwrap.dedent(metadata.split("run: |", 1)[1]).strip()
    start = "python3 -IBS - <<'PY'\n"
    assert script.startswith(start) and script.endswith("\nPY")
    env = {
        **os.environ,
        "GITHUB_ACTION_PATH": str(ROOT),
        "GITHUB_OUTPUT": str(tmp_path / "outputs"),
        "GITHUB_STEP_SUMMARY": str(tmp_path / "summary"),
    }
    for key, default in {
        "plan": "",
        "shards": "",
        "results": "",
        "base-plan": "",
        "current-plan": "",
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
    assert (tmp_path / "outputs").read_text(encoding="utf-8").splitlines() == [
        f"status={status}",
        f"exit-code={code}",
    ]
    return log, (tmp_path / "summary").read_text(encoding="utf-8")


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
        {**PLANS, "shards": "2"},
        {**PLANS, "results": "one.json"},
        {**PLANS, "strict": "sometimes"},
        {**PLANS, "summary-only": "no"},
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
