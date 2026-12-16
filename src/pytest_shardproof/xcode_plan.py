from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass
from pathlib import Path

from .artifacts import parse_object, write_json, write_text
from .output import PLAN_FOOTER, PLAN_FORMAT, prepare_summaries, summary_exit


@dataclass(frozen=True, order=True)
class Selection:
    container: str
    identifier: str
    target: str
    selector: str


@dataclass(frozen=True)
class PlanComparison:
    status: str
    base_selectors: int | None
    current_selectors: int | None
    removed: list[Selection] | None
    added: list[Selection] | None
    errors: list[str]


def _text(value: object) -> str:
    if not isinstance(value, str) or not value.isprintable() or not value.strip():
        raise ValueError("Expected a nonempty target identity or selector")
    return value


def _selection(entry: dict) -> tuple[tuple[str, str, str], set[Selection]]:
    target = entry.get("target")
    if not isinstance(target, dict):
        raise TypeError("Expected a target reference in every test target")
    key = (
        _text(target.get("containerPath")),
        _text(target.get("identifier")),
        _text(target.get("name")),
    )
    if entry.get("enabled", True) is not True:
        raise ValueError("Disabled targets require a full test enumeration")
    if "skippedTests" in entry:
        raise ValueError("Plans with skippedTests require a full test enumeration")
    names = entry.pop("selectedTests", None)
    if not isinstance(names, list) or not names:
        raise ValueError("Each target needs a nonempty selectedTests array of strings")
    selected = set()
    for name in names:
        parts = _text(name).split("/")
        if len(parts) > 2 or not all(p.strip() for p in parts) or "*" in name:
            raise ValueError("Expected a suite name or a single suite/method selector")
        selected.add(Selection(*key, name))
    if len(selected) != len(names):
        raise ValueError("Duplicate selectedTests entries in one target")
    suites = {name for name in names if "/" not in name}
    if any(name.partition("/")[0] in suites for name in names if "/" in name):
        raise ValueError("A suite and its individual methods are both selected")
    return key, selected


def _read_plan(path: Path) -> tuple[str, set[Selection]]:
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected a regular .xctestplan file")
    data = parse_object(path.read_text(encoding="utf-8-sig"))
    if type(data.get("version")) is not int or data["version"] != 1:
        raise ValueError("Expected an Xcode test plan with version 1")
    targets = data.get("testTargets")
    if not isinstance(targets, list) or not targets:
        raise ValueError("Expected a nonempty testTargets array")
    settings = {}
    selected = set()
    for entry in targets:
        if not isinstance(entry, dict):
            raise TypeError("Expected an object for each test target")
        key, names = _selection(entry)
        if key in settings:
            raise ValueError("Repeated target identity")
        settings[key] = entry
        selected.update(names)
    data["testTargets"] = [settings[k] for k in sorted(settings)]
    return json.dumps(data, sort_keys=True, allow_nan=False), selected


def compare_plans(base: Path, current: Path) -> PlanComparison:
    source = "Base plan"
    try:
        before, first = _read_plan(base)
        source = "Current plan"
        after, last = _read_plan(current)
        source = "Cannot compare plans"
        if base.samefile(current):
            raise ValueError("Provide two separate test plan files")
        if before != after:
            raise ValueError("Targets or settings outside selectedTests differ")
        if any("/" not in item.selector for item in first ^ last):
            raise ValueError("Whole-suite selection changed. Compare full enumerations")
    except (OSError, UnicodeError, RecursionError):
        reason = "Cannot read the plan as UTF-8 JSON"
    except (ValueError, TypeError) as error:
        reason = str(error)
    else:
        removed = sorted(first - last)
        return PlanComparison(
            "mismatch" if removed else "passed",
            len(first),
            len(last),
            removed,
            sorted(last - first),
            [],
        )
    return PlanComparison("incomplete", None, None, None, None, [f"{source}: {reason}"])


def _metrics(report: PlanComparison) -> dict[str, int | str]:
    if (
        report.base_selectors is None
        or report.current_selectors is None
        or report.removed is None
        or report.added is None
    ):
        return {"Removed selectors": "unknown", "Added selectors": "unknown"}
    return {
        "Base selectors": report.base_selectors,
        "Current selectors": report.current_selectors,
        "Removed selectors": len(report.removed),
        "Added selectors": len(report.added),
    }


def plan_terminal(report: PlanComparison, *, show_ids: bool = True) -> str:
    lines = [f"Shardproof | Xcode plan: {report.status.upper()}", ""]
    lines.extend(f"  {key:<25}{value}" for key, value in _metrics(report).items())
    lines.extend(f"  ERROR  {reason}" for reason in report.errors)
    if show_ids:
        for label, items in (("Removed", report.removed), ("Added", report.added)):
            if not items:
                continue
            lines.append(f"\n{label}:")
            for item in items[:20]:
                lines.append(f"  {item.target!r}  {item.selector!r}")
            if len(items) > 20:
                lines.append(f"  ... {len(items) - 20} more. Use --json for all IDs.")
    lines.extend(["", PLAN_FOOTER])
    return "\n".join(lines)


def plan_markdown(report: PlanComparison) -> str:
    lines = [
        "## Shardproof",
        "",
        f"**Xcode plan: {report.status.upper()}**",
        "",
        "| Metric | Count |",
        "| --- | ---: |",
    ]
    lines.extend(f"| {key} | {value} |" for key, value in _metrics(report).items())
    if report.errors:
        lines.extend(["", "The plans could not be compared. Check the step log."])
    elif report.removed:
        lines.extend(
            ["", "Review the removed selectors for intentional changes or renames."]
        )
    return "\n".join([*lines, "", PLAN_FOOTER, ""])


def check_plans(args: argparse.Namespace) -> int:
    if args.shards is not None or args.results:
        raise ValueError("Use --shards and --results only with --plan")
    if len(args.compare_plans) != 2:
        raise ValueError("Provide --compare-plans once with a base and a current plan")
    prepare_summaries(args.compare_plans, args.json, args.markdown)
    report = compare_plans(*args.compare_plans)
    print(plan_terminal(report, show_ids=not args.summary_only))
    if args.json:
        write_json(args.json, {"format": PLAN_FORMAT, **asdict(report)})
    if args.markdown:
        write_text(args.markdown, plan_markdown(report))
    return summary_exit(report.status, args.strict)
