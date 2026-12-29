import argparse
import sys
from dataclasses import asdict
from pathlib import Path

import pytest

from . import __version__
from .artifacts import (
    Manifest,
    read_artifact,
    report_paths,
    validate_output,
    write_json,
)
from .demo import demo
from .diff import configure_diff
from .junit import configure_junit
from .output import prepare_summaries, publish_summary, summary_options
from .playwright import configure_playwright
from .verify import verify
from .xcode import configure_xcode


class Collection:
    def __init__(self):
        self.nodes = []
        self.failure = False

    def pytest_configure(self, config):
        if getattr(config.option, "splits", None) is not None:
            raise pytest.UsageError(
                "Collect the full suite without --splits or --group"
            )

    def pytest_collectreport(self, report):
        if report.failed:
            self.failure = True

    def pytest_keyboard_interrupt(self):
        self.failure = True

    def pytest_collection_finish(self, session):
        self.nodes = [item.nodeid for item in session.items]


def collect(args: argparse.Namespace) -> int:
    output = args.output.absolute()
    validate_output(output)
    if output.exists():
        Manifest.load(output)
        output.unlink()
    collector = Collection()
    code = pytest.main(
        ["--collect-only", "-qq", *args.pytest_args], plugins=[collector]
    )
    if code != 0 or collector.failure:
        raise ValueError(
            f"Collection failed (pytest exit {int(code)}). No manifest written."
        )
    plan = Manifest.create(args.shards, collector.nodes)
    write_json(output, asdict(plan))
    print(f"Shardproof | {len(plan.tests)} tests planned across {plan.shards} shards")
    return 0


def check(args: argparse.Namespace) -> int:
    paths, errors = report_paths(args.reports)
    reports = []
    prepare_summaries([args.manifest, *paths], args.json, args.markdown)
    plan = Manifest.load(args.manifest)
    try:
        plan.check_run()
    except ValueError as error:
        errors.append(str(error))
    for path in paths:
        try:
            reports.append(read_artifact(path))
        except (OSError, ValueError) as error:
            errors.append(str(error))
    return publish_summary(args, verify(plan, reports, errors), "Pytest")


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="shardproof",
        description="Compare test runs or check test distribution across CI jobs.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    example = sub.add_parser(
        "demo", help="Reproduce a hidden missing test in a temporary project."
    )
    example.add_argument(
        "--all",
        action="store_true",
        help="Include a correct split and an incomplete run (requires pytest-split).",
    )
    example.add_argument(
        "--xdist", action="store_true", help="Use two pytest-xdist workers per shard."
    )
    example.set_defaults(func=lambda args: demo(full=args.all, xdist=args.xdist))
    plan = sub.add_parser(
        "collect", help="Collect expected pytest IDs without executing tests."
    )
    plan.add_argument(
        "--shards", required=True, type=int, help="Number of expected shards."
    )
    plan.add_argument("--output", required=True, type=Path, help="Manifest JSON path.")
    plan.add_argument(
        "pytest_args", nargs=argparse.REMAINDER, help="Pass pytest options after --."
    )
    plan.set_defaults(func=collect)
    run = sub.add_parser("verify", help="Compare shard reports against the manifest.")
    run.add_argument("--manifest", required=True, type=Path)
    run.add_argument(
        "--reports",
        required=True,
        action="extend",
        nargs="+",
        help="Report paths or glob patterns. Repeat to add more reports.",
    )
    summary_options(run)
    run.set_defaults(func=check)
    configure_diff(
        sub.add_parser(
            "diff", help="Find missing and newly skipped tests between two runs."
        )
    )
    junit = sub.add_parser(
        "junit",
        help="Check JUnit XML for overlap, expected counts or a pytest plan. Group by run and selection with --count-plans.",
    )
    configure_junit(junit)
    configure_playwright(
        sub.add_parser(
            "playwright",
            help="Check Playwright shard lists or execution reports against a test list.",
        )
    )
    xcode = sub.add_parser(
        "xcode",
        help="Check XCTest and Swift Testing jobs or compare Xcode test plans.",
    )
    configure_xcode(xcode)
    args = parser.parse_args()
    if args.command == "collect" and args.pytest_args[:1] == ["--"]:
        args.pytest_args = args.pytest_args[1:]
    try:
        return args.func(args)
    except (OSError, ValueError) as error:
        print(f"Shardproof: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
