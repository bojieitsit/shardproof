from __future__ import annotations

import argparse
import json
import unicodedata
from dataclasses import asdict
from pathlib import Path

from .artifacts import validate_output, write_json, write_text
from .render import (
    MARKDOWN_FOOTER,
    PLAYWRIGHT_MARKDOWN_FOOTER,
    XCODE_MARKDOWN_FOOTER,
    markdown,
    terminal,
)
from .verify import Summary

SUMMARY_FORMAT = "shardproof.summary.v1"
DIFF_FORMAT = "shardproof.diff.v1"
DIFF_FOOTER = (
    "Compare complete runs of the same suite. Review renames and filter changes."
)
PLAN_FORMAT = "shardproof.xcode.plan.v1"
PLAN_FOOTER = (
    "Plan selections describe what Xcode should run. Check results to verify execution."
)
SELECTION_FORMAT = "shardproof.playwright.selection.v1"
SELECTION_FOOTER = (
    "Playwright lists show selection only. Check execution reports to verify what ran."
)
JUNIT_FORMAT = "shardproof.junit.v1"
JUNIT_FOOTER = "JUnit reports alone cannot reveal tests missing from every job."
JUNIT_COUNT_FORMAT = "shardproof.junit.count.v1"
JUNIT_GROUPS_FORMAT = "shardproof.junit.groups.v1"
JUNIT_GROUPS_FOOTER = (
    "Each group uses one collection and matching job metadata. "
    "Equal counts can hide substituted IDs."
)
JUNIT_COUNT_FOOTER = (
    "Counts cannot identify missing tests. Equal totals can hide substituted IDs."
)
JUNIT_PYTEST_FORMAT = "shardproof.junit.pytest.v1"
JUNIT_PYTEST_FOOTER = (
    "Check that the collection and XML reports belong to the same run."
)


def normalized(path: Path) -> Path:
    try:
        resolved = path.resolve()
    except RuntimeError as error:
        raise ValueError("Cannot resolve a path with a symlink loop") from error
    return Path(unicodedata.normalize("NFC", str(resolved)).casefold())


def prepare_summaries(
    inputs: list[Path], detail: Path | None, table: Path | None
) -> None:
    outputs = [path for path in (detail, table) if path is not None]
    reserved = {normalized(path) for path in inputs}
    for path in outputs:
        validate_output(path)
        key = normalized(path)
        if any(parent in reserved for parent in key.parents):
            raise ValueError("Write summaries outside the input paths")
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
            owned = isinstance(previous, dict) and previous.get("format") in (
                SUMMARY_FORMAT,
                DIFF_FORMAT,
                PLAN_FORMAT,
                SELECTION_FORMAT,
                JUNIT_FORMAT,
                JUNIT_COUNT_FORMAT,
                JUNIT_GROUPS_FORMAT,
                JUNIT_PYTEST_FORMAT,
            )
        else:
            text = path.read_text(encoding="utf-8")
            owned = text.startswith(
                "## Shardproof\n\n**Distribution: "
            ) and text.endswith(
                (
                    MARKDOWN_FOOTER + "\n",
                    XCODE_MARKDOWN_FOOTER + "\n",
                    PLAYWRIGHT_MARKDOWN_FOOTER + "\n",
                )
            )
            owned = owned or (
                text.startswith("## Shardproof\n\n**Test run diff: ")
                and text.endswith(DIFF_FOOTER + "\n")
            )
            owned = owned or (
                text.startswith("## Shardproof\n\n**Xcode plan: ")
                and text.endswith(PLAN_FOOTER + "\n")
            )
            owned = owned or (
                text.startswith("## Shardproof\n\n**Playwright selection: ")
                and text.endswith(SELECTION_FOOTER + "\n")
            )
            owned = owned or (
                text.startswith("## Shardproof\n\n**JUnit overlap: ")
                and text.endswith(JUNIT_FOOTER + "\n")
            )
            owned = owned or (
                text.startswith("## Shardproof\n\n**JUnit count: ")
                and text.endswith(JUNIT_COUNT_FOOTER + "\n")
            )
            owned = owned or (
                text.startswith("## Shardproof\n\n**JUnit groups: ")
                and text.endswith(JUNIT_GROUPS_FOOTER + "\n")
            )
            owned = owned or (
                text.startswith("## Shardproof\n\n**JUnit vs pytest: ")
                and text.endswith(JUNIT_PYTEST_FOOTER + "\n")
            )
        if not owned:
            raise ValueError(f"{path}: refusing to overwrite an unrelated file")
    for path in outputs:
        path.unlink(missing_ok=True)


def publish_summary(args: argparse.Namespace, summary: Summary, runner: str) -> int:
    print(terminal(summary, show_ids=not args.summary_only, runner=runner))
    if args.json:
        write_json(args.json, {"format": SUMMARY_FORMAT, **asdict(summary)})
    if args.markdown:
        write_text(args.markdown, markdown(summary, runner=runner))
    return summary_exit(summary.status, args.strict)


def summary_exit(status: str, strict: bool) -> int:
    if status == "incomplete":
        return 2
    if status == "mismatch":
        if strict:
            return 1
        print("\nWarning only. Use --strict to fail on a mismatch.")
    return 0


def summary_options(run: argparse.ArgumentParser) -> None:
    run.add_argument("--strict", action="store_true", help="Return 1 on a mismatch.")
    run.add_argument(
        "--json", type=Path, help="Write detailed JSON, including raw test IDs."
    )
    run.add_argument(
        "--markdown", type=Path, help="Write a counts-only GitHub summary."
    )
    run.add_argument(
        "--summary-only", action="store_true", help="Hide test IDs in terminal output."
    )
