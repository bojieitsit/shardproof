from __future__ import annotations

import re
from pathlib import Path

from .artifacts import Manifest

Case = tuple[str, str]
UNSUPPORTED_CHAR = re.compile(r"[\x00-\x1f\x7f\ud800-\udfff\ufffe\uffff]")
COLLECTION_TOTAL = re.compile(
    r"([0-9]+)(?:/([0-9]+) tests collected \(([0-9]+) deselected\)| tests? collected)"
    r" in [0-9]+(?:\.[0-9]+)?s(?: \([0-9:]+\))?"
)


def read_collection(path: Path) -> list[str]:
    if not path.is_file():
        raise ValueError("Expected a regular pytest collection file")
    try:
        lines = path.read_text(encoding="utf-8-sig").split("\n")
    except UnicodeError as error:
        raise ValueError("Expected UTF-8 pytest collection output") from error
    nodes = [line for line in lines if line]
    total = COLLECTION_TOTAL.fullmatch(nodes.pop()) if nodes else None
    if not total or not nodes:
        raise ValueError(
            "Expected pytest --collect-only -q output with a final test count. "
            "Use --color=no --disable-warnings or supply a Shardproof manifest."
        )
    selected, collected, deselected = total.groups()
    if selected != str(len(nodes)) or (
        collected and int(collected) != len(nodes) + int(deselected)
    ):
        raise ValueError("Pytest collection count does not match the listed IDs")
    return nodes


def pytest_case(node: str) -> Case:
    path, _, tail = node.partition("::")
    names, bracket, params = tail.partition("[")
    *classes, name = names.split("::")
    if (
        not path.endswith(".py")
        or "[" in path
        or not path[:-3]
        or not name.strip()
        or not all(classes)
        or (bracket and not params.endswith("]"))
        or UNSUPPORTED_CHAR.search(node)
    ):
        raise ValueError("Expected standard pytest Python node IDs")
    classname = ".".join([path[:-3].replace("/", "."), *classes])
    return classname, name + bracket + params


def load_plan(
    collection: Path | None, manifest: Path | None, shards: int | None
) -> tuple[dict[Case, str], int]:
    if manifest is not None:
        plan = Manifest.load(manifest)
        if shards is not None and shards != plan.shards:
            raise ValueError("--shards conflicts with the pytest manifest")
        plan.check_run()
        nodes = plan.tests
        shards = plan.shards
    else:
        if collection is None or shards is None:
            raise ValueError("--pytest-collection requires --shards")
        nodes = read_collection(collection)
    expected = {}
    for node in nodes:
        key = pytest_case(node)
        if key in expected:
            raise ValueError("Multiple pytest IDs map to the same JUnit test case")
        expected[key] = node
    return expected, shards
