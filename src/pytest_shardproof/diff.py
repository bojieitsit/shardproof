from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

from . import __version__
from .artifacts import report_paths, write_json, write_text
from .junit import read_cases
from .junit_plan import Case
from .output import (
    DIFF_FOOTER,
    DIFF_FORMAT,
    prepare_summaries,
    summary_exit,
    summary_options,
)
from .playwright import accept_shard
from .playwright_report import PROFILE_ERROR, read_playwright
from .xcode import read_result


@dataclass
class Run:
    only_skips: dict[str | Case, bool] = field(default_factory=dict)
    profile: tuple | None = None

    def add(self, key: str | Case, outcome: str) -> None:
        if outcome == "unknown":
            raise ValueError("Unrecognized test outcome")
        self.only_skips[key] = self.only_skips.get(key, True) and outcome == "skipped"


@dataclass
class RunDiff:
    runner: str
    base_unique: int | None = None
    current_unique: int | None = None
    missing: list[str | Case] | None = None
    added: list[str | Case] | None = None
    newly_skipped: list[str | Case] | None = None
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def status(self) -> str:
        if self.errors:
            return "incomplete"
        return "mismatch" if self.missing or self.newly_skipped else "passed"

    def detail(self) -> dict:
        def ids(items):
            if items is None or self.runner == "xcode":
                return items
            if self.runner == "playwright":
                return [json.loads(item) for item in items]
            return [{"classname": cls, "name": name} for cls, name in items]

        return {
            "format": DIFF_FORMAT,
            "runner": self.runner,
            "status": self.status,
            "base_unique": self.base_unique,
            "current_unique": self.current_unique,
            "missing": ids(self.missing),
            "added": ids(self.added),
            "newly_skipped": ids(self.newly_skipped),
            "errors": self.errors,
            "warnings": self.warnings,
        }

    def render(self, *, markdown: bool = False, show_ids: bool = False) -> str:
        groups = (
            ("Missing", self.missing),
            ("Newly skipped", self.newly_skipped),
            ("Added", self.added),
        )
        metrics = {
            "Base IDs": self.base_unique,
            "Current IDs": self.current_unique,
            **{name: len(ids) if ids is not None else None for name, ids in groups},
        }
        runner = {"junit": "JUnit", "xcode": "Xcode", "playwright": "Playwright"}[
            self.runner
        ]
        heading = f"Test run diff: {self.status.upper()} ({runner})"
        if markdown:
            lines = [
                "## Shardproof",
                "",
                f"**{heading}**",
                "",
                "| Metric | Count |",
                "| --- | ---: |",
            ]
        else:
            lines = [f"Shardproof | {heading}", ""]
        for name, count in metrics.items():
            value = "unknown" if count is None else str(count)
            lines.append(
                f"| {name} | {value} |" if markdown else f"  {name:<20}{value}"
            )
        if markdown:
            if self.errors:
                lines.extend(["", "Cannot compare these reports. Check the step log."])
            if self.warnings:
                lines.extend(
                    ["", "Suite counts differ from the rows used for this comparison."]
                )
        else:
            lines.extend(f"  ERROR  {reason}" for reason in self.errors)
            lines.extend(f"  WARNING  {reason}" for reason in self.warnings)
            if show_ids:
                for name, items in groups:
                    if not items:
                        continue
                    lines.append(f"\n{name}:")
                    lines.extend(f"  {item!r}" for item in items[:20])
                    if len(items) > 20:
                        lines.append(
                            f"  ... {len(items) - 20} more. Use --json for all IDs."
                        )
        return "\n".join([*lines, "", DIFF_FOOTER, ""])


def _read_run(
    paths: list[Path],
    label: str,
    result: RunDiff,
    seen: set[tuple[int, int]],
    allow_count_mismatch: bool,
) -> Run:
    run = Run()
    shard_numbers: set[int] = set()
    for index, path in enumerate(paths, 1):
        source = f"{label} report {index}"
        try:
            info = path.stat()
            identity = (info.st_dev, info.st_ino)
            if identity in seen:
                raise ValueError("Provide separate reports for every job and run")
            seen.add(identity)
            if result.runner == "xcode":
                profile, cases = read_result(path)
                if run.profile is not None and run.profile != profile:
                    raise ValueError(
                        "Different Xcode plan, configuration or destination"
                    )
                run.profile = profile
            elif result.runner == "playwright":
                report = read_playwright(path)
                accept_shard(report, len(paths), shard_numbers, run.profile)
                run.profile = report.profile
                cases = report.cases.items()
            else:
                if not path.is_file():
                    raise ValueError("Expected a regular XML file")
                cases, count_warning = read_cases(path, reject_collection_errors=True)
                if count_warning:
                    if not allow_count_mismatch:
                        raise ValueError("Suite count differs from testcase rows")
                    result.warnings.append(
                        f"{source}: counting testcase rows despite suite count mismatch"
                    )
            for key, outcome in cases:
                run.add(key, outcome)
        except (OSError, UnicodeError, RecursionError):
            result.errors.append(f"{source}: cannot read report")
        except ValueError as error:
            result.errors.append(f"{source}: {error}")
    return run


def compare_runs(
    runner: str,
    base: list[Path],
    current: list[Path],
    *,
    reports_per_run: int = 1,
    allow_count_mismatch: bool = False,
) -> RunDiff:
    result = RunDiff(runner)
    if reports_per_run < 1:
        result.errors.append("Expected a positive --reports-per-run")
    if allow_count_mismatch and runner != "junit":
        result.errors.append("--allow-count-mismatch only applies to JUnit XML")
    for label, paths in (("Base", base), ("Current", current)):
        if len(paths) != reports_per_run:
            result.errors.append(
                f"{label}: expected {reports_per_run} reports, found {len(paths)}"
            )
    if result.errors:
        return result

    seen = set()
    before = _read_run(base, "Base", result, seen, allow_count_mismatch)
    after = _read_run(current, "Current", result, seen, allow_count_mismatch)
    if result.errors:
        return result
    old, new = before.only_skips, after.only_skips
    if before.profile != after.profile:
        result.errors.append(
            PROFILE_ERROR
            if runner == "playwright"
            else "Different Xcode plan, configuration or destination"
        )
    elif old.keys().isdisjoint(new):
        result.errors.append("No shared IDs. Check the suite, filters and ID format")
    else:
        result.base_unique, result.current_unique = len(old), len(new)
        result.missing = sorted(old.keys() - new)
        result.added = sorted(new.keys() - old)
        result.newly_skipped = sorted(
            key for key, skipped in new.items() if skipped and old.get(key) is False
        )
    return result


def check_diff(args: argparse.Namespace) -> int:
    base, base_errors = report_paths(args.base, recursive=True)
    current, current_errors = report_paths(args.current, recursive=True)
    inputs = [*base, *current]
    if base_errors or current_errors:
        inputs.extend(Path(item) for item in [*args.base, *args.current])
    prepare_summaries(inputs, args.json, args.markdown)
    if base_errors or current_errors:
        result = RunDiff(args.runner)
        if base_errors:
            result.errors.append("Base: unmatched report path or pattern")
        if current_errors:
            result.errors.append("Current: unmatched report path or pattern")
    else:
        result = compare_runs(
            args.runner,
            base,
            current,
            reports_per_run=args.reports_per_run,
            allow_count_mismatch=args.allow_count_mismatch,
        )
    text = result.render(show_ids=not args.summary_only)
    encoding = sys.stdout.encoding or "utf-8"
    print(text.encode(encoding, "backslashreplace").decode(encoding), end="")
    if args.json:
        write_json(args.json, result.detail())
    if args.markdown:
        write_text(args.markdown, result.render(markdown=True))
    return summary_exit(result.status, args.strict)


def configure_diff(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument(
        "runner",
        choices=("junit", "xcode", "playwright"),
        help="JUnit XML, Playwright JSON or Xcode .xcresult bundles / exported JSON.",
    )
    for name in ("base", "current"):
        parser.add_argument(
            f"--{name}",
            required=True,
            action="extend",
            nargs="+",
            metavar="REPORT",
            help=f"Paths or quoted globs from the {name} run. Repeat to append.",
        )
    parser.add_argument(
        "--reports-per-run",
        type=int,
        default=1,
        metavar="N",
        help="Expected number of report files on each side (default: 1).",
    )
    parser.add_argument(
        "--allow-count-mismatch",
        action="store_true",
        help="Use JUnit testcase rows despite inconsistent suite counts. Verify the files first.",
    )
    summary_options(parser)
    parser.epilog = DIFF_FOOTER
    parser.set_defaults(func=check_diff)


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="shardproof-diff",
        description="Find missing and newly skipped tests between two runs.",
    )
    configure_diff(parser)
    try:
        return check_diff(parser.parse_args())
    except (OSError, ValueError) as error:
        print(f"Shardproof: {error}", file=sys.stderr)
        return 2
