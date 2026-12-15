from .verify import Summary

MARKDOWN_FOOTER = "Distribution status is separate from the pytest exit status."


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


def terminal(s: Summary, *, show_ids: bool = True) -> str:
    lines = [f"Shardproof | Distribution: {s.status.upper()}", ""]
    lines += [f"  {key:<25}{value}" for key, value in metrics(s).items()]
    if s.outcomes:
        lines.append("")
        lines.append(
            "Pytest outcomes: " + ", ".join(f"{n} {k}" for k, n in s.outcomes.items())
        )
    for reason in s.errors:
        lines.append(f"  ERROR  {reason}")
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


def markdown(s: Summary) -> str:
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
        rows.extend(
            [
                "",
                "Pytest outcomes: "
                + ", ".join(f"{value} {key}" for key, value in s.outcomes.items()),
            ]
        )
    if s.errors:
        rows.extend(
            ["", "Some reports are missing or invalid. Check the verification log."]
        )
    rows.extend(["", MARKDOWN_FOOTER, ""])
    return "\n".join(rows)
