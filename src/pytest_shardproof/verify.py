from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from typing import TypeVar

from .artifacts import Manifest

OUTCOMES = {"passed", "failed", "skipped", "xfailed", "xpassed"}
TestID = TypeVar("TestID")


def attempts(events: list) -> Iterator[tuple[str, str, str]]:
    active = {}
    if not isinstance(events, list) or not events:
        raise ValueError("No test events")
    for event in events:
        if (
            not isinstance(event, list)
            or len(event) != 3
            or not all(isinstance(part, str) and part for part in event)
        ):
            raise ValueError("Malformed test event")
        node, phase, result = event
        if result not in OUTCOMES or (result == "xpassed" and phase != "call"):
            raise ValueError("Unsupported test outcome")
        if phase == "setup" and node not in active:
            active[node] = {"passed": None, "failed": "setup_error"}.get(result, result)
        elif phase == "call" and node in active and active[node] is None:
            active[node] = result
        elif phase == "teardown" and node in active:
            outcome = active.pop(node)
            if outcome is None:
                raise ValueError("Missing call after successful setup")
            yield node, outcome, result
        else:
            raise ValueError("Unexpected test phase or overlapping attempts")
    if active:
        raise ValueError("Unfinished test attempts")


@dataclass
class Summary:
    status: str
    expected: int
    recorded: int
    unique: int
    shards: int
    received: int
    missing: list[str]
    duplicates: dict[str, list[int]]
    repeats: dict[str, list[int]]
    unexpected: list[str]
    outcomes: dict[str, int]
    errors: list[str]


def verify(
    plan: Manifest, reports: list[dict], errors: list[str] | None = None
) -> Summary:
    issues = list(errors or [])
    digest = plan.digest()
    hits = defaultdict(list)
    outcomes = Counter()
    seen = set()
    for report in reports:
        index = report.get("shard")
        if report.get("manifest_sha256") != digest:
            issues.append("Report belongs to a different manifest")
            continue
        if type(index) is not int or not 1 <= index <= plan.shards:
            issues.append("Invalid shard number")
            continue
        if index in seen:
            issues.append(f"Multiple reports for shard {index}")
            continue
        seen.add(index)
        code = report.get("pytest_exit")
        if (
            report.get("complete") is not True
            or type(code) is not int
            or code not in (0, 1)
        ):
            issues.append(f"Shard {index} did not finish normally")
            continue
        try:
            records = list(attempts(report.get("events")))
        except ValueError as error:
            issues.append(f"Shard {index}: {error}")
            continue
        for node, status, teardown in records:
            hits[node].append(index)
            outcomes[status] += 1
            if teardown != "passed":
                suffix = "error" if teardown == "failed" else teardown
                outcomes[f"teardown_{suffix}"] += 1
    return summarize(plan.tests, plan.shards, seen, hits, outcomes, issues)


def overlaps(
    hits: dict[TestID, list[int]],
) -> tuple[dict[TestID, list[int]], dict[TestID, list[int]]]:
    duplicates = {}
    repeats = {}
    for node, indices in hits.items():
        if len(indices) > 1:
            distinct = sorted(set(indices))
            if len(distinct) > 1:
                duplicates[node] = distinct
            if len(distinct) != len(indices):
                repeats[node] = sorted(indices)
    return duplicates, repeats


def summarize(
    tests: list[str],
    shards: int,
    seen: set[int],
    hits: dict[str, list[int]],
    outcomes: Counter[str],
    errors: list[str],
) -> Summary:
    issues = list(errors)
    absent = sorted(set(range(1, shards + 1)) - seen)
    if absent:
        issues.append("Missing shard reports: " + ", ".join(map(str, absent)))

    expected = set(tests)
    missing = [] if issues else sorted(expected - hits.keys())
    unexpected = sorted(hits.keys() - expected)
    duplicates, repeats = overlaps(hits)
    mismatch = missing or unexpected or duplicates or repeats
    return Summary(
        status="incomplete" if issues else "mismatch" if mismatch else "passed",
        expected=len(expected),
        recorded=sum(len(indices) for indices in hits.values()),
        unique=len(hits),
        shards=shards,
        received=len(seen),
        missing=missing,
        duplicates=duplicates,
        repeats=repeats,
        unexpected=unexpected,
        outcomes=dict(sorted(outcomes.items())),
        errors=issues,
    )
