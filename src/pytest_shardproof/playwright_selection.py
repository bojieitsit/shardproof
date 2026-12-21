from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from .output import SELECTION_FOOTER, SELECTION_FORMAT
from .playwright_report import read_inventory, read_shard_list
from .verify import overlaps


@dataclass
class Selection:
    expected: int
    shards: int
    received: int
    declared_shards: int | None = None
    unique: int | None = None
    unscheduled_shards: list[int] | None = None
    unselected: list[str] | None = None
    duplicates: dict[str, list[int]] | None = None
    unexpected: list[str] | None = None
    errors: list[str] = field(default_factory=list)

    @property
    def status(self) -> str:
        if self.errors:
            return "incomplete"
        if (
            self.unscheduled_shards
            or self.unselected
            or self.duplicates
            or self.unexpected
        ):
            return "mismatch"
        return "passed"

    def detail(self) -> dict:
        return {
            "format": SELECTION_FORMAT,
            "status": self.status,
            "expected": self.expected,
            "shards": self.shards,
            "received": self.received,
            "declared_shards": self.declared_shards,
            "unique": self.unique,
            "unscheduled_shards": self.unscheduled_shards,
            "unselected": None
            if self.unselected is None
            else [json.loads(k) for k in self.unselected],
            "duplicates": None
            if self.duplicates is None
            else [
                {"id": json.loads(k), "shards": self.duplicates[k]}
                for k in sorted(self.duplicates)
            ],
            "unexpected": None
            if self.unexpected is None
            else [json.loads(k) for k in self.unexpected],
            "errors": self.errors,
        }

    def render(self, *, markdown: bool = False, show_ids: bool = False) -> str:
        groups = (
            ("Unselected IDs", self.unselected),
            ("Cross-shard duplicates", self.duplicates),
            ("Unexpected IDs", self.unexpected),
        )
        metrics = {
            "Job lists": f"{self.received}/{self.shards}",
            "Declared shards": self.declared_shards,
            "Expected IDs": self.expected,
            "Unique selected IDs": self.unique,
            **{
                name: len(items) if items is not None else None
                for name, items in groups
            },
        }
        heading = f"Playwright selection: {self.status.upper()}"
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
        for name, value in metrics.items():
            count = "unknown" if value is None else str(value)
            lines.append(
                f"| {name} | {count} |" if markdown else f"  {name:<25}{count}"
            )
        if self.unscheduled_shards:
            lines.extend(
                [
                    "",
                    f"The {self.shards} scheduled jobs use --shard=N/{self.declared_shards}. Check the total for this project selection.",
                ]
            )
            if not markdown:
                indices = ", ".join(map(str, self.unscheduled_shards[:20]))
                more = " ..." if len(self.unscheduled_shards) > 20 else ""
                lines.append(f"Unscheduled shards: {indices}{more}")
        if self.errors:
            if markdown:
                lines.extend(["", "Cannot compare these lists. Check the step log."])
            else:
                lines.extend(f"  ERROR  {reason}" for reason in self.errors)
        if show_ids and not markdown:
            for name, items in groups:
                if not items:
                    continue
                lines.append(f"\n{name}:")
                for key in sorted(items)[:20]:
                    suffix = (
                        f" (shards: {', '.join(map(str, items[key]))})"
                        if isinstance(items, dict)
                        else ""
                    )
                    lines.append(f"  {key!r}{suffix}")
                if len(items) > 20:
                    lines.append(
                        f"  ... {len(items) - 20} more. Use --json for all IDs."
                    )
        return "\n".join([*lines, "", SELECTION_FOOTER, ""])


def verify_lists(
    plan: Path, shards: int, paths: list[Path], *, unmatched: bool = False
) -> Selection:
    inventory = read_inventory(plan, shards)
    result = Selection(len(inventory.cases), shards, len(paths))
    if unmatched:
        result.errors.append("Unmatched Playwright list path or pattern")
    if len(paths) != shards:
        result.errors.append(f"Expected {shards} job lists, received {len(paths)}")
    seen = set()
    hits = defaultdict(list)
    totals = set()
    for index, path in enumerate(paths, 1):
        try:
            current, total, cases = read_shard_list(path, inventory.profile)
        except (OSError, RecursionError):
            result.errors.append(f"List {index}: cannot read Playwright list")
        except ValueError as error:
            result.errors.append(f"List {index}: {error}")
        else:
            totals.add(total)
            if current in seen:
                result.errors.append(f"Multiple lists for Playwright shard {current}")
            seen.add(current)
            for key in cases:
                hits[key].append(current)

    if len(totals) > 1:
        result.errors.append("Playwright lists declare different shard totals")
    if result.errors:
        return result

    total = totals.pop()
    result.declared_shards = total
    result.unscheduled_shards = sorted(set(range(1, total + 1)) - seen)
    result.unique = len(hits)
    result.unselected = sorted(inventory.cases.keys() - hits.keys())
    result.unexpected = sorted(hits.keys() - inventory.cases.keys())
    result.duplicates, _ = overlaps(hits)
    return result
