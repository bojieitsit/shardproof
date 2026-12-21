from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path

from .diff import compare_runs
from .playwright import verify_playwright
from .playwright_selection import verify_lists
from .render import markdown, terminal
from .xcode import verify_xcode
from .xcode_plan import compare_plans, plan_markdown, plan_terminal


@dataclass
class Verdict:
    status: str
    log: str
    summary: str
    finding: str
    counts: dict[str, int | str] = field(default_factory=dict)


def flag(name: str) -> bool:
    value = os.environ[name].strip().lower()
    if value not in ("true", "false"):
        raise ValueError(f"{name} must be true or false")
    return value == "true"


def paths(value: str) -> list[Path]:
    return [Path(p) for p in value.splitlines() if p.strip()]


def compare(show_ids: bool, allow_count_mismatch: bool) -> Verdict:
    runner = os.environ["COMPARE"]
    base = paths(os.environ["BASE_REPORTS"])
    current = paths(os.environ["CURRENT_REPORTS"])
    expected = os.environ["REPORTS_PER_RUN"] or "1"
    if runner not in ("junit", "playwright", "xcode") or not base or not current:
        raise ValueError(
            "Provide compare (junit, playwright or xcode), base-reports and current-reports"
        )
    if not expected.isdecimal() or int(expected) < 1:
        raise ValueError("Provide a positive reports-per-run count")
    if allow_count_mismatch and runner != "junit":
        raise ValueError("Use allow-count-mismatch only with JUnit XML")
    report = compare_runs(
        runner,
        base,
        current,
        reports_per_run=int(expected),
        allow_count_mismatch=allow_count_mismatch,
    )
    counts = {
        name: len(items) if items is not None else "unknown"
        for name, items in (
            ("missing-count", report.missing),
            ("newly-skipped-count", report.newly_skipped),
            ("added-count", report.added),
        )
    }
    return Verdict(
        report.status,
        report.render(show_ids=show_ids),
        report.render(markdown=True),
        f"{counts['missing-count']} missing and {counts['newly-skipped-count']} newly skipped test IDs",
        counts,
    )


def verify(show_ids: bool) -> Verdict:
    base = os.environ["BASE_PLAN"]
    current = os.environ["CURRENT_PLAN"]
    xcode_plan = os.environ["PLAN"]
    playwright_plan = os.environ["PLAYWRIGHT_PLAN"]
    if xcode_plan and playwright_plan:
        raise ValueError("Use separate steps for plan and playwright-plan")
    plan = xcode_plan or playwright_plan
    shards = os.environ["SHARDS"]
    results = os.environ["RESULTS"]
    lists = os.environ["PLAYWRIGHT_LISTS"]
    if lists and (results or not playwright_plan):
        raise ValueError(
            "Use playwright-lists with playwright-plan and shards, without results"
        )
    allow_mismatch = flag("ALLOW_COUNT_MISMATCH")
    run_inputs = ("COMPARE", "BASE_REPORTS", "CURRENT_REPORTS", "REPORTS_PER_RUN")
    if allow_mismatch or any(os.environ[key] for key in run_inputs):
        if base or current or plan or shards or results:
            raise ValueError("Use a separate step for comparing test runs")
        return compare(show_ids, allow_mismatch)
    if base or current:
        if plan or shards or results:
            raise ValueError("Use separate steps for test plans and job results")
        if not base.strip() or not current.strip():
            raise ValueError("Provide both base-plan and current-plan")
        comparison = compare_plans(Path(base), Path(current))
        return Verdict(
            comparison.status,
            plan_terminal(comparison, show_ids=show_ids),
            plan_markdown(comparison),
            "removed Xcode test selectors",
        )
    reports = paths(lists or results)
    if not plan.strip() or not shards or not reports:
        raise ValueError(
            "Provide plan or playwright-plan, shards and results. "
            "For Playwright selection, supply playwright-lists instead of results."
        )
    if not shards.isdecimal():
        raise ValueError("Provide a positive shard count")
    if lists:
        selection = verify_lists(Path(plan), int(shards), reports)
        return Verdict(
            selection.status,
            selection.render(show_ids=show_ids),
            selection.render(markdown=True),
            "a Playwright test selection mismatch",
        )
    if playwright_plan:
        runner, check = "Playwright", verify_playwright
    else:
        runner, check = "Xcode", verify_xcode
    report = check(Path(plan), int(shards), reports)
    return Verdict(
        report.status,
        terminal(report, show_ids=show_ids, runner=runner),
        markdown(report, runner=runner),
        "a test distribution mismatch",
    )


def main() -> int:
    try:
        strict = flag("STRICT")
        result = verify(not flag("SUMMARY_ONLY"))
    except (OSError, ValueError) as error:
        result = Verdict(
            "error",
            f"Shardproof: {error}",
            "## Shardproof\n\nVerification could not start. Check the step log.\n",
            "",
        )
        code = 2
    else:
        code = {"passed": 0, "mismatch": int(strict), "incomplete": 2}[result.status]

    token = secrets.token_hex(24)
    print(f"::stop-commands::{token}")
    print(result.log)
    print(f"::{token}::")
    if result.status == "mismatch" and code == 0:
        print(f"::warning::Shardproof found {result.finding}.")

    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as stream:
        stream.write(result.summary)
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
        print(f"status={result.status}", f"exit-code={code}", sep="\n", file=stream)
        for key, value in result.counts.items():
            print(f"{key}={value}", file=stream)
    return code
