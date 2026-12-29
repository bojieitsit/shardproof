from __future__ import annotations

import argparse
import stat
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from xml.parsers import expat

from . import __version__
from .artifacts import report_paths, write_json, write_text
from .junit_groups import Group, group_reports, sidecar_path
from .junit_plan import Case, load_plan
from .output import (
    JUNIT_COUNT_FOOTER,
    JUNIT_COUNT_FORMAT,
    JUNIT_FOOTER,
    JUNIT_FORMAT,
    JUNIT_GROUPS_FOOTER,
    JUNIT_GROUPS_FORMAT,
    JUNIT_PYTEST_FOOTER,
    JUNIT_PYTEST_FORMAT,
    prepare_summaries,
    summary_exit,
    summary_options,
)
from .verify import overlaps

Matches = dict[Case, list[int]]
RESULTS = {"failure": "failed", "error": "error", "skipped": "skipped"}


def reported_outcome(attributes: dict[str, str]) -> str:
    status = attributes.get("result", attributes.get("status", "passed")).lower()
    if status in ("passed", "pass", "success", "run", "completed"):
        return "passed"
    if status in ("skipped", "notrun", "disabled", "suppressed"):
        return "skipped"
    if status in ("failed", "failure", "fail"):
        return "failed"
    return "error" if status == "error" else "unknown"


def read_cases(
    path: Path, *, reject_collection_errors: bool = False
) -> tuple[list[tuple[Case, str]], bool]:
    suites = []
    cases = []
    count_warning = False
    ignored = 0
    current = None
    outcome = None

    def reject_doctype(*_):
        raise ValueError("DOCTYPE is not supported")

    def start(tag: str, attributes: dict[str, str]) -> None:
        nonlocal current, outcome, ignored
        tag = tag.rsplit("}", 1)[-1]
        if ignored:
            ignored += 1
            return
        if tag in ("testsuite", "testsuites"):
            if current is not None:
                raise ValueError("Unexpected suite inside testcase")
            suites.append((tag, len(cases), attributes.get("tests")))
        elif not suites:
            raise ValueError("Expected a testsuite or testsuites root")
        elif tag == "testcase":
            if current is not None or suites[-1][0] != "testsuite":
                raise ValueError("Expected testcase directly inside testsuite")
            if "classname" not in attributes or not attributes.get("name", "").strip():
                raise ValueError("Each testcase needs classname and a nonblank name")
            current = attributes
            outcome = None
        else:
            if current is not None and tag in RESULTS:
                if (
                    reject_collection_errors
                    and tag == "error"
                    and attributes.get("message") == "collection failure"
                ):
                    raise ValueError("Possible pytest collection failure")
                if outcome not in (None, RESULTS[tag]):
                    raise ValueError("Conflicting testcase outcomes")
                outcome = RESULTS[tag]
            ignored = 1

    def end(tag: str) -> None:
        nonlocal current, ignored, count_warning
        if ignored:
            ignored -= 1
            return
        if tag.rsplit("}", 1)[-1] == "testcase":
            key = (current["classname"], current["name"])
            result = outcome or reported_outcome(current)
            if (
                reject_collection_errors
                and result == "error"
                and (not key[0].strip() or key == ("pytest", "internal"))
            ):
                raise ValueError("Possible pytest collection or internal error")
            cases.append((key, result))
            current = None
        else:
            _, start_index, declared = suites.pop()
            if declared is not None and declared.strip() != str(
                len(cases) - start_index
            ):
                count_warning = True

    parser = expat.ParserCreate(namespace_separator="}")
    parser.StartDoctypeDeclHandler = reject_doctype
    parser.StartElementHandler = start
    parser.EndElementHandler = end
    try:
        with path.open("rb") as stream:
            parser.ParseFile(stream)
    except expat.ExpatError as error:
        raise ValueError(
            f"Invalid XML at line {error.lineno}, column {error.offset}"
        ) from error
    except (LookupError, UnicodeError) as error:
        raise ValueError("Invalid XML encoding") from error
    if not cases:
        raise ValueError("Report contains no test cases")
    return cases, count_warning


def entries(matches: Matches) -> list[dict]:
    return [
        {"classname": classname, "name": name, "shards": indices}
        for (classname, name), indices in sorted(matches.items())
    ]


@dataclass
class Comparison:
    expected: int | None = None
    missing: list[str] | None = None
    unexpected: Matches | None = None


@dataclass
class Audit:
    reports: list[Path]
    shards: int | None
    received: int
    unique: int
    duplicates: Matches
    repeats: Matches
    outcomes: Counter[str]
    errors: list[str]
    warnings: list[str]
    comparison: Comparison | None = None
    expected_count: int | None = None

    @property
    def count_delta(self) -> int | None:
        if self.errors or self.expected_count is None:
            return None
        return self.unique - self.expected_count

    @property
    def status(self) -> str:
        if self.errors:
            return "incomplete"
        if self.comparison and (self.comparison.missing or self.comparison.unexpected):
            return "mismatch"
        return "mismatch" if self.duplicates or self.count_delta else "passed"

    def detail(self) -> dict:
        plan = self.comparison
        result = {
            "format": JUNIT_PYTEST_FORMAT if plan else JUNIT_FORMAT,
            "status": self.status,
            "reports": [str(path) for path in self.reports],
            "shards": self.shards,
            "received": self.received,
            "recorded": sum(self.outcomes.values()),
            "unique": self.unique,
            "expected": plan.expected if plan else None,
            "missing": plan.missing if plan else None,
            "unexpected": (
                entries(plan.unexpected)
                if plan and plan.unexpected is not None
                else None
            ),
            "duplicates": entries(self.duplicates),
            "repeats": entries(self.repeats),
            "outcomes": dict(sorted(self.outcomes.items())),
            "errors": self.errors,
            "warnings": self.warnings,
        }
        if self.expected_count is not None:
            result.update(
                format=JUNIT_COUNT_FORMAT,
                expected=self.expected_count,
                count_delta=self.count_delta,
            )
        return result

    def render(
        self, *, markdown: bool = False, show_ids: bool = False, group_label: str = ""
    ) -> str:
        plan = self.comparison
        if plan:
            title, footer = "JUnit vs pytest", JUNIT_PYTEST_FOOTER
        elif self.expected_count is not None:
            title, footer = "JUnit count", JUNIT_COUNT_FOOTER
        else:
            title, footer = "JUnit overlap", JUNIT_FOOTER
        heading = f"{title}: {self.status.upper()}"
        metrics = {
            "Valid reports": f"{self.received}/{self.shards or len(self.reports)}",
            "Test case records": sum(self.outcomes.values()),
            "Unique IDs": self.unique,
            "Cross-report duplicates": len(self.duplicates),
            "Within-report repeats": len(self.repeats),
            "Missing tests": "unknown",
        }
        if plan:
            metrics["Planned tests"] = plan.expected or "unknown"
            metrics["Unexpected IDs"] = "unknown"
            if plan.missing is not None and plan.unexpected is not None:
                metrics["Missing tests"] = len(plan.missing)
                metrics["Unexpected IDs"] = len(plan.unexpected)
        elif self.expected_count is not None:
            metrics["Expected unique IDs"] = self.expected_count
            delta = self.count_delta
            metrics["Unique minus expected"] = "unknown" if delta is None else delta
        if self.warnings:
            metrics["Report count warnings"] = len(self.warnings)
        if markdown:
            lines = [
                "## Shardproof",
                "",
                f"**{heading}**",
                "",
                "| Metric | Count |",
                "| --- | ---: |",
            ]
            lines.extend(f"| {key} | {value} |" for key, value in metrics.items())
        else:
            lines = [
                f"{group_label}: {self.status.upper()}"
                if group_label
                else f"Shardproof | {heading}",
                "",
            ]
            lines.extend(f"  {key:<25}{value}" for key, value in metrics.items())
        if self.outcomes:
            counts = ", ".join(f"{n} {key}" for key, n in sorted(self.outcomes.items()))
            lines.extend(["", f"JUnit outcomes: {counts}"])
        if not markdown:
            lines.extend(f"  ERROR  {reason}" for reason in self.errors)
            lines.extend(f"  WARNING  {reason}" for reason in self.warnings)
            if show_ids:
                if plan and plan.missing:
                    lines.append("\nMissing:")
                    lines.extend(f"  {node!r}" for node in plan.missing[:20])
                    if len(plan.missing) > 20:
                        lines.append(
                            f"  ... {len(plan.missing) - 20} more. Use --json for all IDs."
                        )
                for title, matches in [
                    ("Unexpected", plan.unexpected if plan else None),
                    ("Duplicate", self.duplicates),
                    ("Repeated", self.repeats),
                ]:
                    if not matches:
                        continue
                    lines.append(f"\n{title}:")
                    for case in sorted(matches)[:20]:
                        sources = ", ".join(
                            repr(str(self.reports[i - 1])) for i in matches[case]
                        )
                        lines.append(f"  {case!r} (reports: {sources})")
                    if len(matches) > 20:
                        lines.append(
                            f"  ... {len(matches) - 20} more. Use --json for all IDs."
                        )
        if not group_label:
            lines.extend(["", footer, ""])
        return "\n".join(lines)


def audit(
    paths: list[Path],
    shards: int | None,
    errors: list[str],
    *,
    collection: Path | None = None,
    manifest: Path | None = None,
    expected_count: int | None = None,
) -> Audit:
    issues = list(errors)
    warnings = []
    comparison = None
    expected = {}
    if expected_count is not None:
        if expected_count < 1:
            issues.append("Expected --expected-count to be positive")
        if shards is None:
            issues.append("--expected-count requires --shards")
    if collection is not None or manifest is not None:
        comparison = Comparison()
        try:
            expected, shards = load_plan(collection, manifest, shards)
            comparison.expected = len(expected)
        except OSError:
            issues.append("Cannot read the pytest plan")
        except ValueError as error:
            issues.append(str(error))
    if len(paths) < 2:
        issues.append("Provide at least two JUnit reports, one per shard")
    if shards is not None and shards < 2:
        issues.append("Expected --shards to be at least 2")
    elif shards is not None and shards != len(paths):
        issues.append(f"Expected {shards} reports, found {len(paths)}")
    seen = set()
    hits = defaultdict(list)
    outcomes = Counter()
    received = 0
    for index, path in enumerate(paths, 1):
        try:
            info = path.stat()
            if not stat.S_ISREG(info.st_mode):
                raise ValueError("Expected a regular file")
            identity = (info.st_dev, info.st_ino)
            if identity in seen:
                raise ValueError("Report supplied more than once")
            seen.add(identity)
            cases, count_warning = read_cases(
                path, reject_collection_errors=expected_count is not None
            )
        except OSError:
            issues.append(f"Report {index}: cannot read file")
            continue
        except ValueError as error:
            issues.append(f"Report {index}: {error}")
            continue
        received += 1
        if count_warning and (comparison or expected_count is not None):
            issues.append(f"Report {index}: suite count differs from testcase rows")
        elif count_warning:
            warnings.append(
                f"Report {index}: suite count differs from testcase rows. "
                "Only reported IDs were compared."
            )
        if expected and not any(key in expected for key, _ in cases):
            issues.append(
                f"Report {index}: no IDs match the plan. Check the root and JUnit prefix."
            )
        if comparison and any(
            not key[0].strip() or (key == ("pytest", "internal") and outcome == "error")
            for key, outcome in cases
        ):
            issues.append(f"Report {index}: pytest collection or internal error row")
        for key, outcome in cases:
            hits[key].append(index)
            outcomes[outcome] += 1
    duplicates, repeats = overlaps(hits)
    if comparison and not issues:
        comparison.missing = sorted(expected[key] for key in expected.keys() - hits)
        comparison.unexpected = {key: hits[key] for key in hits.keys() - expected}
    return Audit(
        paths,
        shards,
        received,
        len(hits),
        duplicates,
        repeats,
        outcomes,
        issues,
        warnings,
        comparison,
        expected_count,
    )


@dataclass
class GroupedAudit:
    groups: list[tuple[Group, Audit]]
    errors: list[str]

    @property
    def status(self) -> str:
        statuses = {result.status for _, result in self.groups}
        if self.errors or "incomplete" in statuses:
            return "incomplete"
        return "mismatch" if "mismatch" in statuses else "passed"

    def detail(self) -> dict:
        return {
            "format": JUNIT_GROUPS_FORMAT,
            "status": self.status,
            "errors": self.errors,
            "groups": [
                {
                    **result.detail(),
                    "plan": str(group.plan),
                    "report_shards": sorted(group.reports),
                }
                for group, result in self.groups
            ],
        }

    def render(self, *, markdown: bool = False, show_ids: bool = False) -> str:
        heading = f"JUnit groups: {self.status.upper()}"
        if markdown:
            lines = [
                "## Shardproof",
                "",
                f"**{heading}**",
                "",
                "| Group | Status | Reports | Unique | Expected | Delta | Overlaps |",
                "| ---: | --- | ---: | ---: | ---: | ---: | ---: |",
            ]
            for i, (_, result) in enumerate(self.groups, 1):
                delta = result.count_delta
                lines.append(
                    f"| {i} | {result.status.upper()} | {result.received}/{result.shards} "
                    f"| {result.unique} | {result.expected_count} "
                    f"| {'unknown' if delta is None else delta} | {len(result.duplicates)} |"
                )
            if self.errors:
                lines.extend(
                    ["", f"Input errors: {len(self.errors)}. Check the job log."]
                )
        else:
            lines = [f"Shardproof | {heading}"]
            lines.extend(f"  ERROR  {error}" for error in self.errors)
            for i, (group, result) in enumerate(self.groups, 1):
                label = f"Group {i}"
                if show_ids:
                    label += f" ({str(group.plan)!r})"
                lines.extend(["", result.render(show_ids=show_ids, group_label=label)])
        lines.extend(["", JUNIT_GROUPS_FOOTER, ""])
        return "\n".join(lines)


def check_junit(args: argparse.Namespace) -> int:
    paths, errors = report_paths(args.reports, recursive=True)
    if args.count_plans:
        plans, plan_errors = report_paths(args.count_plans, recursive=True)
        inputs = [*plans, *paths, *(sidecar_path(path) for path in paths)]
        prepare_summaries(inputs, args.json, args.markdown)
        errors.extend(plan_errors)
        groups = group_reports(plans, paths, args.shards, errors)
        checks = []
        for group in groups:
            check = audit(
                group.ordered_reports,
                args.shards,
                group.errors,
                expected_count=group.expected,
            )
            checks.append((group, check))
        result = GroupedAudit(checks, errors)
    else:
        plan = args.pytest_collection or args.manifest
        prepare_summaries([*paths, plan] if plan else paths, args.json, args.markdown)
        result = audit(
            paths,
            args.shards,
            errors,
            collection=args.pytest_collection,
            manifest=args.manifest,
            expected_count=args.expected_count,
        )
    text = result.render(show_ids=not args.summary_only)
    encoding = sys.stdout.encoding or "utf-8"
    print(text.encode(encoding, "backslashreplace").decode(encoding), end="")
    if args.json:
        write_json(args.json, result.detail())
    if args.markdown:
        write_text(args.markdown, result.render(markdown=True))
    return summary_exit(result.status, args.strict)


def configure_junit(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument(
        "--reports",
        required=True,
        action="extend",
        nargs="+",
        help="One JUnit XML file per job. Supply two or more paths or quoted globs.",
    )
    parser.add_argument(
        "--shards", type=int, help="Require this many report files per group."
    )
    source = parser.add_mutually_exclusive_group()
    source.add_argument(
        "--count-plans",
        action="extend",
        nargs="+",
        metavar="PLAN",
        help="Group XML files using adjacent .xml.json sidecars and one count plan per selection. Requires --shards.",
    )
    source.add_argument(
        "--expected-count",
        type=int,
        metavar="N",
        help="Expect N unique (classname, name) pairs across all reports. Requires --shards.",
    )
    source.add_argument(
        "--pytest-collection",
        type=Path,
        help="Compare native pytest XML with pytest --collect-only -q output. Requires --shards.",
    )
    source.add_argument(
        "--manifest",
        type=Path,
        help="Compare native pytest XML with a plan from shardproof collect.",
    )
    summary_options(parser)
    parser.epilog = JUNIT_FOOTER
    parser.set_defaults(func=check_junit)


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="shardproof-junit",
        description="Find overlap in JUnit XML and check an expected count or pytest plan.",
    )
    configure_junit(parser)
    try:
        return check_junit(parser.parse_args())
    except (OSError, ValueError) as error:
        print(f"Shardproof: {error}", file=sys.stderr)
        return 2
