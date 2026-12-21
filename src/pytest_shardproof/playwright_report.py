from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .artifacts import parse_object

PROFILE_ERROR = "Different Playwright version, projects or browsers"


@dataclass(frozen=True)
class PlaywrightReport:
    profile: tuple
    shard: tuple[int, int] | None
    cases: dict[str, str]
    attempts: int
    shard_hint: str | None = None


def _objects(value: object) -> list[dict]:
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise ValueError("Invalid Playwright report structure")
    return value


def _text(value: object, *, empty: bool = False) -> str:
    if not isinstance(value, str) or (not value and not empty):
        raise ValueError("Invalid Playwright identifier")
    try:
        value.encode("utf-8")
    except UnicodeError:
        raise ValueError("Invalid Playwright identifier") from None
    return value


def _config(report: dict, listing: bool) -> dict:
    config = report.get("config")
    if not isinstance(config, dict) or "shard" not in config:
        raise ValueError("Incomplete Playwright configuration")
    argv = config.get("argv")
    if argv is not None and (
        not isinstance(argv, list)
        or not all(isinstance(arg, str) for arg in argv)
        or ("--list" in argv) != listing
    ):
        if listing:
            raise ValueError("Expected a Playwright --list report")
        raise ValueError("Expected a Playwright execution report")
    reporters = config.get("reporter", [])
    if isinstance(reporters, list):
        for item in reporters:
            if not isinstance(item, list) or len(item) != 2 or item[0] != "json":
                continue
            if isinstance(item[1], dict) and item[1].get("onlyFailures"):
                raise ValueError("Disable onlyFailures for Playwright JSON reports")
    return config


def _projects(config: dict) -> dict[str, str]:
    projects = {}
    for project in _objects(config.get("projects")):
        key = _text(project.get("id"), empty=True)
        if key in projects:
            raise ValueError("Duplicate Playwright project ID")
        repeat = project.get("repeatEach")
        if type(repeat) is not int or repeat != 1:
            raise ValueError("Playwright requires repeatEach=1")
        projects[key] = _text(project.get("name"), empty=True)
    if not projects:
        raise ValueError("No Playwright projects")
    return projects


def _profile(config: dict, projects: dict[str, str]) -> tuple:
    selected = []
    if "filteredProjects" in config:
        ids = set()
        names = Counter(projects.values())
        for project in _objects(config["filteredProjects"]):
            name = _text(project.get("name"), empty=True)
            names[name] -= 1
            if names[name] < 0:
                raise ValueError("Invalid Playwright project selection")
            has_id = "__projectId" in project
            key = _text(project.get("__projectId", ""), empty=True)
            if has_id:
                if key in ids or projects.get(key) != name:
                    raise ValueError("Invalid selected Playwright project ID")
                ids.add(key)
            use = project.get("use", {})
            browser = _text(
                use.get("browserName", "") if isinstance(use, dict) else None,
                empty=True,
            )
            selected.append((name, has_id, key, browser))
        if not selected:
            raise ValueError("Empty Playwright project selection")
    return (
        _text(config.get("version")),
        tuple(sorted(projects.items())),
        tuple(sorted(selected)),
    )


def _shard(config: dict) -> tuple[int, int] | None:
    shard = config["shard"]
    if shard is None:
        return None
    if isinstance(shard, dict):
        current, total = shard.get("current"), shard.get("total")
        if type(current) is int and type(total) is int and 1 <= current <= total:
            return current, total
    raise ValueError("Invalid Playwright shard")


def _shard_hint(config: dict) -> str | None:
    argv = config.get("argv") or []
    if config["shard"] is None and "--" in argv:
        for arg in argv[argv.index("--") + 1 :]:
            if arg == "--shard" or arg.startswith("--shard="):
                return (
                    "Playwright received --shard after --. "
                    "Move --shard before the separator or remove the extra --."
                )
    return None


def _outcome(case: dict, listing: bool) -> str:
    expected, status = case.get("expectedStatus"), case.get("status")
    if expected not in ("passed", "failed", "skipped"):
        raise ValueError("Invalid Playwright expected status")
    results = _objects(case.get("results"))
    if listing:
        if results or status != "skipped":
            raise ValueError("Expected a Playwright --list report")
        return "planned"
    if not results:
        raise ValueError(
            "Missing Playwright attempts, check for --list or an incomplete run"
        )
    attempts = []
    for index, result in enumerate(results):
        retry, actual = result.get("retry"), result.get("status")
        if type(retry) is not int or retry != index:
            raise ValueError("Invalid Playwright retry sequence")
        if actual not in ("passed", "failed", "timedOut", "skipped"):
            raise ValueError("Interrupted or invalid Playwright attempt")
        if actual != "skipped" or expected == "skipped":
            attempts.append(actual)
    if not attempts:
        raise ValueError("Playwright did not run a selected test")
    if all(item == expected for item in attempts):
        aggregate = "skipped" if expected == "skipped" else "expected"
        outcome = "xfailed" if expected == "failed" else expected
    elif expected in attempts:
        aggregate = outcome = "flaky"
    else:
        aggregate = "unexpected"
        outcome = "xpassed" if attempts[-1] == "passed" else attempts[-1]
    if status != aggregate:
        raise ValueError("Playwright outcome disagrees with attempts")
    return outcome


def _specs(suite: dict, titles: tuple[str, ...] = ()):
    specs = _objects(suite.get("specs"))
    children = _objects(suite.get("suites", []))
    if not specs and not children:
        raise ValueError("Empty Playwright suite")
    for spec in specs:
        _text(spec.get("file"))
        title = _text(spec.get("title"))
        tests = _objects(spec.get("tests"))
        if not tests:
            raise ValueError("Empty Playwright spec")
        for case in tests:
            yield (*titles, title), case
    for child in children:
        name = _text(child.get("title"), empty=True)
        yield from _specs(child, (*titles, name) if name else titles)


def _read(path: Path, *, listing: bool) -> PlaywrightReport:
    if not path.is_file():
        raise OSError("Expected a regular Playwright report file")
    try:
        report = parse_object(path.read_text(encoding="utf-8-sig"))
    except ValueError:
        raise ValueError("Invalid Playwright JSON") from None
    if report.get("errors") != []:
        raise ValueError("Missing or nonempty Playwright errors array")
    config = _config(report, listing)
    projects = _projects(config)
    profile = _profile(config, projects)
    shard = _shard(config)
    cases = {}
    counts = Counter()
    attempts = 0
    for suite in _objects(report.get("suites")):
        file = _text(suite.get("file"))
        for titles, case in _specs(suite):
            project = _text(case.get("projectId"), empty=True)
            if project not in projects or projects[project] != case.get("projectName"):
                raise ValueError("Invalid Playwright project reference")
            key = json.dumps(
                [project, file, *titles], ensure_ascii=False, separators=(",", ":")
            )
            if key in cases:
                raise ValueError("Duplicate Playwright test ID")
            cases[key] = _outcome(case, listing)
            counts[case["status"]] += 1
            attempts += len(case["results"])
    if not cases and shard is None:
        raise ValueError("No Playwright tests")
    stats = report.get("stats")
    if not isinstance(stats, dict) or any(
        type(stats.get(key)) is not int or stats[key] != counts[key]
        for key in ("expected", "unexpected", "flaky", "skipped")
    ):
        raise ValueError("Playwright stats disagree with test outcomes")
    return PlaywrightReport(profile, shard, cases, attempts, _shard_hint(config))


def read_playwright(path: Path, *, plan: bool = False) -> PlaywrightReport:
    report = _read(path, listing=plan)
    if plan and report.shard is not None:
        raise ValueError("Generate the Playwright plan without sharding")
    return report


def read_inventory(plan: Path, shards: int) -> PlaywrightReport:
    if not 1 <= shards <= 10000:
        raise ValueError("Expected 1 to 10000 shards")
    try:
        return read_playwright(plan, plan=True)
    except (OSError, RecursionError) as error:
        raise ValueError("Cannot read Playwright plan") from error


def read_shard_list(path: Path, profile: tuple) -> tuple[int, int, dict[str, str]]:
    report = _read(path, listing=True)
    if report.profile != profile:
        raise ValueError(PROFILE_ERROR)
    if report.shard is None:
        raise ValueError(
            report.shard_hint or "Generate each job list with --list and --shard"
        )
    current, total = report.shard
    if total > 10000:
        raise ValueError("Expected at most 10000 Playwright shards")
    return current, total, report.cases
