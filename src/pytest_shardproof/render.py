from .verify import Summary

MARKDOWN_FOOTER = "Distribution status is separate from the pytest exit status."
PLAYWRIGHT_MARKDOWN_FOOTER = (
    "Distribution status is separate from the Playwright exit status."
)
XCODE_MARKDOWN_FOOTER = (
    "Distribution status is separate from the xcodebuild exit status."
)


def metrics(s: Summary) -> dict:
    return {
        "Shard reports": f"{s.received}/{s.shards}",
        "Expected tests": s.expected,
        "Recorded attempts": s.recorded,
        "Unique tests": s.unique,
        "Missing tests": len(s.missing) if not s.errors else "unknown",
        "Cross-shard duplicates": len(s.duplicates),
        "Within-shard repeats": len(s.repeats),
        "Unexpected tests": len(s.unexpected),
    }


def _outcomes(s: Summary, runner: str) -> str:
    return f"{runner} outcomes: " + ", ".join(f"{n} {k}" for k, n in s.outcomes.items())


def terminal(s: Summary, *, show_ids: bool = True, runner: str = "Pytest") -> str:
    lines = [f"Shardproof | Distribution: {s.status.upper()}", ""]
    lines += [f"  {key:<25}{value}" for key, value in metrics(s).items()]
    if s.outcomes:
        lines.extend(["", _outcomes(s, runner)])
    for reason in s.errors:
        lines.append(f"  ERROR  {reason}")
    if runner == "Xcode" and any(
        name.count("/") == 1 and not name.endswith(")") for name in s.missing
    ):
        lines.append(
            "\nIf a flat plan lists an empty XCTest class, "
            "enumerate again with -test-enumeration-style hierarchical."
        )
    if not show_ids:
        return "\n".join(lines)
    for title, items in [
        ("Missing", s.missing),
        ("Duplicate", s.duplicates),
        ("Repeated", s.repeats),
        ("Unexpected", s.unexpected),
    ]:
        if not items:
            continue
        lines.append(f"\n{title}:")
        for node in sorted(items)[:20]:
            details = ""
            if isinstance(items, dict):
                details = " (shards: " + ", ".join(map(str, items[node])) + ")"
            lines.append(f"  {node!r}{details}")
        if len(items) > 20:
            lines.append(f"  ... {len(items) - 20} more. Use --json for all IDs.")
    return "\n".join(lines)


def markdown(s: Summary, *, runner: str = "Pytest") -> str:
    rows = [
        "## Shardproof",
        "",
        f"**Distribution: {s.status.upper()}**",
        "",
        "| Metric | Count |",
        "| --- | ---: |",
    ]
    rows += [f"| {key} | {value} |" for key, value in metrics(s).items()]
    if s.outcomes:
        rows.extend(["", _outcomes(s, runner)])
    if s.errors:
        rows.extend(
            ["", "Some reports are missing or invalid. Check the verification log."]
        )
    footer = {
        "Xcode": XCODE_MARKDOWN_FOOTER,
        "Playwright": PLAYWRIGHT_MARKDOWN_FOOTER,
    }.get(runner, MARKDOWN_FOOTER)
    rows.extend(["", footer, ""])
    return "\n".join(rows)
