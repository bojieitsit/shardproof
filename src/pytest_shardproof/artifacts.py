from __future__ import annotations

import glob
import hashlib
import json
import os
import platform
import subprocess
from dataclasses import asdict, dataclass
from importlib.metadata import version
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

SCHEMA = 1


def revision_id() -> str:
    revision = os.getenv("GITHUB_SHA", "")
    try:
        git = subprocess.run(
            ["git", "rev-parse", "--verify", "HEAD"],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
        if git.returncode == 0:
            revision = git.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    return revision


def context() -> dict[str, str]:
    return {
        "revision": revision_id(),
        "python": platform.python_implementation() + "-" + platform.python_version(),
        "platform": platform.system() + "-" + platform.machine(),
        "pytest": version("pytest"),
        "ci_run": os.getenv("GITHUB_RUN_ID", ""),
        "ci_attempt": os.getenv("GITHUB_RUN_ATTEMPT", ""),
    }


def validate_output(path: Path) -> None:
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError(f"{path}: output must be a regular file")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        ) as stream:
            tmp = Path(stream.name)
            stream.write(text)
        os.replace(tmp, path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def write_json(path: Path, data: dict) -> None:
    write_text(path, json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n")


def _unique_keys(pairs: list[tuple]) -> dict:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON keys")
    return obj


def parse_object(text: str) -> dict:
    try:
        data = json.loads(text, object_pairs_hook=_unique_keys)
    except (ValueError, RecursionError) as error:
        raise ValueError("Invalid JSON") from error
    if isinstance(data, dict):
        return data
    raise ValueError("Expected a JSON object")


def report_paths(
    patterns: list[str], *, recursive: bool = False
) -> tuple[list[Path], list[str]]:
    paths = []
    errors = []
    for pattern in patterns:
        matches = (
            [pattern]
            if Path(pattern).is_file()
            else sorted(glob.glob(pattern, recursive=recursive))
        )
        if not matches:
            errors.append(f"No report matching {pattern!r}")
        paths.extend(Path(name) for name in matches)
    return paths, errors


def read_artifact(path: Path) -> dict:
    if not path.is_file():
        raise ValueError(f"{path}: expected a regular file")
    try:
        data = parse_object(path.read_text(encoding="utf-8"))
    except ValueError as error:
        raise ValueError(f"{path}: invalid JSON") from error
    if type(data.get("schema")) is not int or data["schema"] != SCHEMA:
        raise ValueError(f"{path}: unsupported artifact schema")
    return data


@dataclass(frozen=True)
class Manifest:
    run_id: str
    context: dict[str, str]
    shards: int
    tests: list[str]
    schema: int = SCHEMA

    def __post_init__(self):
        if type(self.shards) is not int or not 1 <= self.shards <= 10000:
            raise ValueError("Expected 1 to 10000 shards")
        if not isinstance(self.run_id, str) or not self.run_id:
            raise ValueError("Missing run ID")
        if (
            not isinstance(self.context, dict)
            or not self.context
            or not all(isinstance(value, str) for value in self.context.values())
        ):
            raise ValueError("Invalid run context")
        if (
            not isinstance(self.tests, list)
            or not self.tests
            or not all(isinstance(item, str) and item for item in self.tests)
        ):
            raise ValueError("Expected a non-empty list of test IDs")
        if len(set(self.tests)) != len(self.tests):
            raise ValueError("Collection contains duplicate test IDs")

    @classmethod
    def create(cls, shards: int, tests: list[str]):
        return cls(uuid4().hex, context(), shards, tests)

    @classmethod
    def load(cls, path: Path):
        try:
            return cls(**read_artifact(path))
        except TypeError as error:
            raise ValueError(f"{path}: invalid manifest") from error

    def digest(self) -> str:
        payload = json.dumps(asdict(self), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(payload.encode()).hexdigest()

    def check_run(self) -> None:
        for variable, key in (
            ("GITHUB_RUN_ID", "ci_run"),
            ("GITHUB_RUN_ATTEMPT", "ci_attempt"),
        ):
            value = os.getenv(variable)
            if value and value != self.context.get(key):
                raise ValueError(f"{variable} does not match the manifest")
        revision = revision_id()
        planned = self.context.get("revision")
        if revision and (planned or os.getenv("GITHUB_RUN_ID")) and revision != planned:
            raise ValueError("Current revision does not match the manifest")

    def check_context(self) -> None:
        current = context()
        for key in current.keys() | self.context.keys():
            if current.get(key) != self.context.get(key):
                raise ValueError(f"Different {key} in manifest and current job")
