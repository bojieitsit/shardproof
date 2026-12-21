import argparse
import re
import subprocess
import sys
from collections import Counter, defaultdict
from importlib.resources import files
from pathlib import Path
from tempfile import TemporaryDirectory

from . import __version__
from .artifacts import parse_object, write_json
from .output import prepare_summaries, publish_summary, summary_options
from .render import terminal
from .verify import Summary, summarize
from .xcode_plan import check_plans

OUTCOMES = {
    "Passed": "passed",
    "Failed": "failed",
    "Skipped": "skipped",
    "Expected Failure": "xfailed",
}


def _text(obj: dict, key: str) -> str:
    value = obj.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Missing or invalid Xcode field: {key}")
    return value


def _objects(value: object, key: str) -> list[dict]:
    if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
        raise ValueError(f"Expected an array of objects in {key}")
    return value


def _one(obj: dict, key: str) -> dict:
    values = _objects(obj.get(key), key)
    if len(values) != 1:
        raise ValueError(f"Expected exactly one entry in {key}")
    return values[0]


def _read(path: Path) -> dict:
    if path.is_file():
        return parse_object(path.read_text(encoding="utf-8"))
    if not path.is_dir() or path.suffix.casefold() != ".xcresult":
        raise ValueError("Expected an Xcode result bundle or an exported JSON file")
    try:
        result = subprocess.run(
            [
                "xcrun",
                "xcresulttool",
                "get",
                "test-results",
                "tests",
                "--path",
                str(path.resolve()),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=120,
            check=False,
        )
    except FileNotFoundError as error:
        raise ValueError("Install Xcode or supply exported JSON") from error
    except subprocess.TimeoutExpired as error:
        raise ValueError("xcresulttool timed out") from error
    if result.returncode:
        raise ValueError(f"xcresulttool failed with exit code {result.returncode}")
    return parse_object(result.stdout.decode("utf-8"))


def _hierarchical_tests(plan: dict) -> list[str]:
    tests = []
    stack = [(plan, (), False)]
    while stack:
        node, path, inherited = stack.pop()
        kind = _text(node, "kind")
        name = _text(node, "name")
        disabled = node.get("disabled", False)
        if disabled is not True and disabled is not False:
            raise ValueError("Invalid disabled flag in Xcode enumeration")
        disabled = inherited or disabled
        children = _objects(node.get("children", []), "children")
        if node is plan:
            if kind != "plan" or any(
                child.get("kind") != "target" for child in children
            ):
                raise ValueError("Expected an Xcode plan containing test targets")
        else:
            if "/" in name:
                raise ValueError("Ambiguous name in Xcode enumeration")
            path = (*path, name)
            if kind == "test":
                if children:
                    raise ValueError("Unexpected children under an Xcode test")
                if not disabled:
                    tests.append("/".join(path))
            elif kind not in ("class", "suite", "target") or (
                kind == "target" and len(path) != 1
            ):
                raise ValueError("Unsupported node in Xcode enumeration")
        stack.extend((child, path, disabled) for child in reversed(children))
    return tests


def _plan(path: Path) -> tuple[str, list[str]]:
    if not path.is_file():
        raise ValueError("Expected an Xcode test enumeration JSON file")
    data = _read(path)
    if data.get("errors") != []:
        raise ValueError("Invalid enumeration or Xcode reported errors")
    plan = _one(data, "values")
    if "kind" in plan or "children" in plan:
        if any(key in plan for key in ("testPlan", "enabledTests", "disabledTests")):
            raise ValueError("Mixed flat and hierarchical Xcode enumerations")
        name = _text(plan, "name")
        tests = _hierarchical_tests(plan)
    else:
        name = _text(plan, "testPlan")
        enabled = _objects(plan.get("enabledTests"), "enabledTests")
        tests = [_text(item, "identifier") for item in enabled]
    if not tests or len(set(tests)) != len(tests):
        raise ValueError("Expected a nonempty list of unique Xcode test IDs")
    if any("/" not in test or not all(test.split("/")) for test in tests):
        raise ValueError("Expected complete Xcode test IDs")
    return name, tests


def _profile(data: dict) -> tuple:
    device = _one(data, "devices")
    config = _one(data, "testPlanConfigurations")
    return (
        _text(config, "configurationName"),
        _text(config, "configurationId"),
        _text(device, "architecture"),
        _text(device, "modelName"),
        _text(device, "osVersion"),
        device.get("osBuildNumber"),
        device.get("platform"),
    )


def _distinct_argument_groups(case: dict, children: list[dict]) -> bool:
    if not any(
        group.get("nodeType") == "Arguments" and group.get("children")
        for group in children
    ):
        return False
    url = case.get("nodeIdentifierURL")
    if not isinstance(url, str) or not url.startswith("test://") or "?" in url:
        return False
    prefix = url + "?args="
    seen = set()
    for group in children:
        if group.get("nodeType") != "Arguments":
            return False
        outcome = group.get("result")
        if not isinstance(outcome, str) or outcome not in OUTCOMES:
            return False
        runs = _objects(group.get("children", []), "children")
        if runs and (len(runs) < 2 or "nodeIdentifierURL" in group):
            return False
        for run in runs or [group]:
            if runs and (
                run.get("nodeType") != "Repetition"
                or run.get("nodeIdentifier") != "0"
                or _objects(run.get("children", []), "children")
                or _text(run, "result") not in OUTCOMES
            ):
                return False
            identifier = run.get("nodeIdentifierURL")
            if not isinstance(identifier, str) or not identifier.startswith(prefix):
                return False
            key = identifier[len(prefix) :]
            if not re.fullmatch("[0-9a-f]{64}", key) or key in seen:
                return False
            seen.add(key)
    return True


def _cases(root: dict) -> list[tuple[str, str]]:
    cases = []
    stack = [(root, None, False)]
    while stack:
        node, target, inside_case = stack.pop()
        kind = _text(node, "nodeType")
        if kind in {"Repetition", "Test Case Run", "Device", "Test Plan Configuration"}:
            raise ValueError("Repeated or multi-destination runs are unsupported")
        if inside_case:
            if kind in {
                "Test Case",
                "Test Suite",
                "Unit test bundle",
                "UI test bundle",
            }:
                raise ValueError("Unexpected nested test inside a case")
        elif kind in {"Unit test bundle", "UI test bundle"}:
            if target is not None:
                raise ValueError("Unexpected nested test bundle")
            target = _text(node, "name")
        elif kind == "Test Case":
            if not target:
                raise ValueError("Test case has no enclosing bundle")
            identifier = _text(node, "nodeIdentifier")
            outcome = OUTCOMES.get(_text(node, "result"))
            if not outcome:
                raise ValueError("Test case has no completed outcome")
            cases.append((f"{target}/{identifier}", outcome))
            inside_case = True
        elif kind != "Test Suite" and node is not root:
            raise ValueError("Unsupported Xcode test hierarchy")
        children = _objects(node.get("children", []), "children")
        if kind == "Test Case" and _distinct_argument_groups(node, children):
            continue
        if not inside_case and not children:
            raise ValueError("Empty Xcode test group")
        stack.extend((child, target, inside_case) for child in children)
    if not cases or _text(root, "result") not in OUTCOMES:
        raise ValueError("Incomplete Xcode test run")
    if root["result"] == "Failed" and not any(
        outcome == "failed" for _, outcome in cases
    ):
        raise ValueError("Test plan failed without a recorded test failure")
    return cases


def read_result(path: Path) -> tuple[tuple, list[tuple[str, str]]]:
    data = _read(path)
    profile = _profile(data)
    root = _one(data, "testNodes")
    if root.get("nodeType") != "Test Plan":
        raise ValueError("Result does not match the enumerated test plan")
    return (_text(root, "name"), *profile), _cases(root)


def verify_xcode(plan: Path, shards: int, results: list[Path]) -> Summary:
    if not 1 <= shards <= 10000:
        raise ValueError("Expected 1 to 10000 shards")
    name, tests = _plan(plan)
    errors = []
    hits = defaultdict(list)
    outcomes = Counter()
    seen = set()
    files = set()
    profile = None
    if len(results) > shards:
        errors.append("More result paths than expected shards")
    for index, path in enumerate(results[:shards], 1):
        try:
            info = path.stat()
            identity = (info.st_dev, info.st_ino)
            if identity in files:
                raise ValueError("The same result was supplied more than once")
            files.add(identity)
            (result_plan, *current), cases = read_result(path)
            if profile is not None and current != profile:
                raise ValueError("Different test configuration or destination")
            if result_plan != name:
                raise ValueError("Result does not match the enumerated test plan")
        except OSError:
            errors.append(f"Shard {index}: cannot read result")
            continue
        except ValueError as error:
            errors.append(f"Shard {index}: {error}")
            continue
        profile = current
        seen.add(index)
        for node, outcome in cases:
            hits[node].append(index)
            outcomes[outcome] += 1
    return summarize(tests, shards, seen, hits, outcomes, errors)


def replay_snapkit() -> int:
    fixture = files("pytest_shardproof").joinpath("snapkit.json")
    data = parse_object(fixture.read_text(encoding="utf-8"))
    print("SnapKit 5.7.1 | Local iOS simulator experiment")
    with TemporaryDirectory(prefix="shardproof-xcode-") as directory:
        paths = {
            key: Path(directory) / f"{key}.json"
            for key in ("plan", "first", "second", "overlap")
        }
        for key, path in paths.items():
            write_json(path, data[key])
        clean = verify_xcode(paths["plan"], 2, [paths["first"], paths["second"]])
        print(f"Control: {clean.unique} unique tests in {clean.recorded} results.")
        if clean.status != "passed" or clean.unique != 31:
            raise ValueError("The SnapKit control did not match its plan")
        print("We deliberately replaced test 17 with test 16 in job 2.\n")
        overlap = verify_xcode(paths["plan"], 2, [paths["first"], paths["overlap"]])
        print(terminal(overlap, runner="Xcode"))
        if (
            overlap.status != "mismatch"
            or overlap.recorded != 31
            or overlap.unique != 30
            or len(overlap.missing) != 1
            or len(overlap.duplicates) != 1
        ):
            raise ValueError("The SnapKit experiment did not reproduce the overlap")
    print("\nDemo complete. Verification caught the expected mismatch.")
    return 0


def check_xcode(args: argparse.Namespace) -> int:
    if args.compare_plans:
        return check_plans(args)
    if args.demo:
        if any(
            (
                args.shards is not None,
                args.results,
                args.json,
                args.markdown,
                args.strict,
                args.summary_only,
            )
        ):
            raise ValueError("Run --demo by itself")
        return replay_snapkit()
    if args.shards is None or not args.results:
        raise ValueError("Provide --shards and --results with --plan")
    prepare_summaries([args.plan, *args.results], args.json, args.markdown)
    summary = verify_xcode(args.plan, args.shards, args.results)
    return publish_summary(args, summary, "Xcode")


def configure_xcode(xcode: argparse.ArgumentParser) -> None:
    xcode.add_argument("--version", action="version", version=__version__)
    source = xcode.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--demo", action="store_true", help="Replay a local SnapKit split offline."
    )
    source.add_argument(
        "--compare-plans",
        metavar=("BASE", "CURRENT"),
        nargs=2,
        action="extend",
        type=Path,
        help="Review removed method selectors in two .xctestplan files.",
    )
    source.add_argument(
        "--plan",
        type=Path,
        help="Flat or hierarchical JSON from xcodebuild -enumerate-tests.",
    )
    xcode.add_argument("--shards", type=int, help="Expected number of jobs.")
    xcode.add_argument(
        "--results",
        action="extend",
        nargs="+",
        type=Path,
        help=(
            "One .xcresult bundle or xcresulttool tests JSON per job, in shard order. "
            "Repeat to append more results."
        ),
    )
    summary_options(xcode)
    xcode.set_defaults(func=check_xcode)


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="shardproof-xcode",
        description="Check XCTest and Swift Testing jobs or compare Xcode test plans.",
    )
    configure_xcode(parser)
    args = parser.parse_args()
    try:
        return check_xcode(args)
    except (OSError, ValueError) as error:
        print(f"Shardproof: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
