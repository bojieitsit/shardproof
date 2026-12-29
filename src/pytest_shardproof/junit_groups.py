from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

from .artifacts import parse_object

PLAN_FORMAT = "shardproof.junit.plan.v1"
SIDECAR_FORMAT = "shardproof.junit.sidecar.v1"
FIELDS = (
    "revision",
    "python",
    "pytest",
    "platform",
    "markers",
    "keywords",
    "ci_run",
    "ci_attempt",
)


def sidecar_path(xml: Path) -> Path:
    return xml.parent / (xml.name + ".json")


def xml_digest(xml: Path) -> str:
    if not xml.is_file():
        raise ValueError("Expected a regular XML file")
    digest = hashlib.sha256()
    with xml.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def metadata(path: Path, kind: str) -> tuple[dict, tuple[str, ...]]:
    try:
        if not path.is_file():
            raise ValueError("Missing or invalid metadata file")
        data = parse_object(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError) as error:
        raise ValueError("Cannot read metadata file") from error
    fields = {"expected"} if kind == PLAN_FORMAT else {"shard", "shards", "xml_sha256"}
    if data.get("format") != kind or set(data) != fields | {"format", "context"}:
        raise ValueError("Invalid metadata format")
    ctx = data["context"]
    if (
        not isinstance(ctx, dict)
        or set(ctx) != set(FIELDS)
        or not all(isinstance(value, str) for value in ctx.values())
        or not all(
            ctx[key].strip() for key in ("revision", "python", "pytest", "platform")
        )
    ):
        raise ValueError("Invalid run context")
    return data, tuple(ctx[key] for key in FIELDS)


@dataclass
class Group:
    plan: Path
    expected: int
    reports: dict[int, Path] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)

    @property
    def ordered_reports(self) -> list[Path]:
        return [self.reports[i] for i in sorted(self.reports)]


def different_fields(key: tuple[str, ...], candidate: tuple[str, ...]) -> list[str]:
    return [name for i, name in enumerate(FIELDS) if key[i] != candidate[i]]


def group_reports(
    plans: list[Path], paths: list[Path], shards: int | None, errors: list[str]
) -> list[Group]:
    groups: dict[tuple[str, ...], Group] = {}
    if shards is None or not 2 <= shards <= 10000:
        errors.append("--count-plans requires --shards between 2 and 10000")
        return []
    for index, path in enumerate(plans, 1):
        try:
            data, key = metadata(path, PLAN_FORMAT)
            expected = data["expected"]
            if type(expected) is not int or expected < 1:
                raise ValueError("Expected a positive test count")
            if key in groups:
                groups[key].errors.append("Multiple plans for the same context")
            else:
                groups[key] = Group(path, expected)
        except ValueError as error:
            errors.append(f"Plan {index}: {error}")
    if not groups:
        errors.append("No valid count plans")
        return []
    seen = set()
    for index, path in enumerate(paths, 1):
        try:
            data, key = metadata(sidecar_path(path), SIDECAR_FORMAT)
            if key not in groups:
                differences = min(
                    (different_fields(key, other) for other in groups), key=len
                )
                raise ValueError(
                    "No matching plan. Closest plan differs in "
                    + ", ".join(differences)
                )
            group = groups[key]
            shard, total = data["shard"], data["shards"]
            if type(shard) is not int or not 1 <= shard <= shards:
                raise ValueError("Invalid shard number")
            if total is not None and (type(total) is not int or total != shards):
                raise ValueError("Shard total differs from --shards")
            if shard in group.reports:
                group.errors.append(f"Duplicate report for shard {shard}")
                continue
            info = path.stat()
            identity = (info.st_dev, info.st_ino)
            if identity in seen:
                raise ValueError("XML file supplied more than once")
            if data["xml_sha256"] != xml_digest(path):
                raise ValueError("XML does not match its sidecar")
            seen.add(identity)
            group.reports[shard] = path
        except OSError:
            errors.append(f"Report {index}: cannot read XML")
        except ValueError as error:
            errors.append(f"Report {index}: {error}")
    return list(groups.values())
