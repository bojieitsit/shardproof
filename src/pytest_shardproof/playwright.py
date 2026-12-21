from __future__ import annotations

import argparse
import sys
from collections import Counter, defaultdict
from pathlib import Path

from . import __version__
from .artifacts import report_paths, write_json, write_text
from .output import prepare_summaries, publish_summary, summary_exit, summary_options
from .playwright_report import (
    PROFILE_ERROR,
    PlaywrightReport,
    read_inventory,
    read_playwright,
)
from .playwright_selection import verify_lists
from .verify import Summary, summarize


def accept_shard(
    report: PlaywrightReport, total: int, seen: set[int], profile: tuple | None
) -> int:
    if profile is not None and report.profile != profile:
        raise ValueError(PROFILE_ERROR)
    current, count = report.shard or (1, 1)
    if count != total:
        raise ValueError(
            report.shard_hint or f"Expected a Playwright shard from a {total}-job run"
        )
    if current in seen:
        raise ValueError(f"Multiple reports for Playwright shard {current}")
    seen.add(current)
    return current


def verify_playwright(
    plan: Path, shards: int, results: list[Path], *, unmatched: bool = False
) -> Summary:
    inventory = read_inventory(plan, shards)
    errors = ["Unmatched Playwright report path or pattern"] if unmatched else []
    hits = defaultdict(list)
    outcomes = Counter()
    seen = set()
    recorded = 0
    for index, path in enumerate(results, 1):
        try:
            report = read_playwright(path)
            shard = accept_shard(report, shards, seen, inventory.profile)
        except (OSError, RecursionError):
            errors.append(f"Report {index}: cannot read Playwright report")
        except ValueError as error:
            errors.append(f"Report {index}: {error}")
        else:
            recorded += report.attempts
            for key, outcome in report.cases.items():
                hits[key].append(shard)
                outcomes[outcome] += 1
    summary = summarize(list(inventory.cases), shards, seen, hits, outcomes, errors)
    summary.recorded = recorded
    return summary


def check_playwright(args: argparse.Namespace) -> int:
    patterns = args.lists or args.reports
    paths, errors = report_paths(patterns, recursive=True)
    inputs = [args.plan, *paths]
    if errors:
        inputs.extend(Path(item) for item in patterns)
    prepare_summaries(inputs, args.json, args.markdown)
    if args.lists:
        selection = verify_lists(args.plan, args.shards, paths, unmatched=bool(errors))
        print(selection.render(show_ids=not args.summary_only))
        if args.json:
            write_json(args.json, selection.detail())
        if args.markdown:
            write_text(args.markdown, selection.render(markdown=True))
        return summary_exit(selection.status, args.strict)
    result = verify_playwright(args.plan, args.shards, paths, unmatched=bool(errors))
    return publish_summary(args, result, "Playwright")


def configure_playwright(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument(
        "--plan",
        required=True,
        type=Path,
        help="Unsharded Playwright --list --reporter=json inventory.",
    )
    parser.add_argument(
        "--shards", required=True, type=int, help="Expected number of test jobs."
    )
    jobs = parser.add_mutually_exclusive_group(required=True)
    jobs.add_argument(
        "--lists",
        "--list",
        action="extend",
        nargs="+",
        metavar="LIST",
        help="Check selection before execution with one --list --shard JSON file per scheduled job. Accepts paths or quoted globs.",
    )
    jobs.add_argument(
        "--reports",
        action="extend",
        nargs="+",
        metavar="REPORT",
        help="One Playwright JSON report per job. Accepts paths or quoted globs in any order.",
    )
    summary_options(parser)
    parser.set_defaults(func=check_playwright)


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="shardproof-playwright",
        description="Check Playwright shard lists or execution reports against a complete test list.",
    )
    configure_playwright(parser)
    try:
        return check_playwright(parser.parse_args())
    except (OSError, ValueError) as error:
        print(f"Shardproof: {error}", file=sys.stderr)
        return 2
