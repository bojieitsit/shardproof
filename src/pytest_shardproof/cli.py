import argparse
import glob
import json
import sys
import unicodedata
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path

import pytest

from .artifacts import Manifest, read_artifact, validate_output, write_json, write_text
from .demo import demo
from .render import MARKDOWN_FOOTER, markdown, terminal
from .verify import verify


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


SUMMARY_FORMAT = "shardproof.summary.v1"


def prepare_summaries(
    inputs: list[Path], detail: Path | None, table: Path | None
) -> None:
    def normalized(path: Path) -> str:
        return unicodedata.normalize("NFC", str(path.resolve())).casefold()

    outputs = [path for path in (detail, table) if path is not None]
    reserved = {normalized(path) for path in inputs}
    for path in outputs:
        validate_output(path)
        key = normalized(path)
        if key in reserved or any(
            path.exists() and other.exists() and path.samefile(other)
            for other in inputs
        ):
            raise ValueError("Report and summary paths must be distinct")
        reserved.add(key)
        if not path.exists():
            continue
        if path == detail:
            try:
                previous = json.loads(path.read_text(encoding="utf-8"))
            except (ValueError, RecursionError):
                previous = None
            owned = (
                isinstance(previous, dict) and previous.get("format") == SUMMARY_FORMAT
            )
        else:
            text = path.read_text(encoding="utf-8")
            owned = text.startswith(
                "## Shardproof\n\n**Distribution: "
            ) and text.endswith(MARKDOWN_FOOTER + "\n")
        if not owned:
            raise ValueError(f"{path}: refusing to overwrite an unrelated file")
    for path in outputs:
        path.unlink(missing_ok=True)


def check(args: argparse.Namespace) -> int:
    paths = []
    errors = []
    reports = []
    for pattern in args.reports:
        matches = [pattern] if Path(pattern).is_file() else sorted(glob.glob(pattern))
        if not matches:
            errors.append(f"No report matching {pattern!r}")
        paths.extend(Path(name) for name in matches)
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
    summary = verify(plan, reports, errors)
    print(terminal(summary, show_ids=not args.summary_only))
    if args.json:
        write_json(args.json, {"format": SUMMARY_FORMAT, **asdict(summary)})
    if args.markdown:
        write_text(args.markdown, markdown(summary))
    if summary.status == "incomplete":
        return 2
    if summary.status == "mismatch":
        if args.strict:
            return 1
        print("\nWarning only. Use --strict to fail on a mismatch.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="shardproof",
        description="Shardproof checks for missing and duplicate tests across pytest jobs.",
    )
    parser.add_argument(
        "--version", action="version", version=version("pytest-shardproof")
    )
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
        "--reports", required=True, nargs="+", help="Report paths or glob patterns."
    )
    run.add_argument(
        "--strict", action="store_true", help="Return 1 on a distribution mismatch."
    )
    run.add_argument(
        "--json", type=Path, help="Write detailed JSON, including raw node IDs."
    )
    run.add_argument(
        "--markdown", type=Path, help="Write a counts-only GitHub summary."
    )
    run.add_argument(
        "--summary-only", action="store_true", help="Hide test IDs in terminal output."
    )
    run.set_defaults(func=check)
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
