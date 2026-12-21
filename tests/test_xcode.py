import json
import subprocess
import sys
from pathlib import Path

import pytest

from pytest_shardproof.output import prepare_summaries
from pytest_shardproof.xcode import read_result, verify_xcode

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
EXPORTS = EXAMPLES / "ios" / "exports"
UI_EXPORTS = EXAMPLES / "ios-ui" / "exports"
PLAN = EXPORTS / "plan.json"
TREE = EXPORTS / "hierarchy.json"
CART = EXPORTS / "cart.json"
SHIPPING = EXPORTS / "shipping.json"
DRIFT = EXPORTS / "drift.json"


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def run(
    project: Path,
    *results: Path | str,
    code: int = 0,
    plan: Path = PLAN,
    strict: bool = True,
    summary_only: bool = False,
) -> str:
    args = [
        sys.executable,
        "-m",
        "pytest_shardproof",
        "xcode",
        "--plan",
        str(plan),
        "--shards",
        "2",
        "--results",
        *map(str, results),
        "--json",
        "summary.json",
        "--markdown",
        "summary.md",
    ]
    if strict:
        args.append("--strict")
    if summary_only:
        args.append("--summary-only")
    result = subprocess.run(
        args, cwd=project, check=False, capture_output=True, text=True, timeout=30
    )
    output = result.stdout + result.stderr
    assert result.returncode == code, output
    assert "Traceback" not in output
    return output


def test_xctest_and_parameterized_swift_testing_count_once(tmp_path: Path) -> None:
    run(tmp_path, CART, SHIPPING)
    summary = read(tmp_path / "summary.json")
    assert summary["status"] == "passed"
    assert summary["expected"] == summary["recorded"] == summary["unique"] == 4
    assert summary["outcomes"] == {"passed": 4}


def test_read_result_preserves_plan_profile_and_function_ids() -> None:
    profile, cases = read_result(SHIPPING)
    assert profile == (
        "Checkout",
        "Test Scheme Action",
        "1",
        "arm64",
        "iPhone 18 Pro",
        "27.2",
        "24B8117",
        "iOS Simulator",
    )
    assert sorted(cases) == [
        ("CheckoutTests/ShippingTests/paidShipping(cents:)", "passed"),
        ("CheckoutTests/ShippingTests/threshold()", "passed"),
    ]


def test_read_result_requires_a_named_plan(tmp_path: Path) -> None:
    data = read(CART)
    del data["testNodes"][0]["name"]
    path = tmp_path / "unnamed.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="name"):
        read_result(path)


def test_first_result_must_match_the_enumeration(tmp_path: Path) -> None:
    data = read(CART)
    data["testNodes"][0]["name"] = "OtherPlan"
    path = tmp_path / "other.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    profile, _ = read_result(path)
    assert profile[0] == "OtherPlan"
    output = run(tmp_path, path, SHIPPING, code=2)
    assert "Shard 1: Result does not match the enumerated test plan" in output


def tree_plan(directory: Path, target: dict) -> Path:
    tree = read(TREE)
    tree["values"][0]["children"] = [target]
    path = directory / "tree.json"
    path.write_text(json.dumps(tree), encoding="utf-8")
    return path


def test_empty_xctest_class_is_not_a_test(tmp_path: Path) -> None:
    target = read(TREE)["values"][0]["children"][0]
    target["children"].append({"kind": "class", "name": "BaseCase"})
    plan = tree_plan(tmp_path, target)
    run(tmp_path, CART, SHIPPING, plan=plan)
    summary = read(tmp_path / "summary.json")
    assert summary["expected"] == summary["unique"] == 4
    assert summary["status"] == "passed"
    run(tmp_path, CART, DRIFT, plan=plan, code=1)
    overlap = read(tmp_path / "summary.json")
    assert overlap["missing"] == ["CheckoutTests/ShippingTests/threshold()"]
    assert overlap["duplicates"] == {"CheckoutTests/CartTests/testTwoItems()": [1, 2]}


def test_flat_plan_keeps_ambiguous_ids_and_suggests_hierarchy(tmp_path: Path) -> None:
    flat = read(PLAN)
    extra = ["CheckoutTests/BaseCase", "CheckoutTests/standaloneTest()"]
    flat["values"][0]["enabledTests"].extend({"identifier": name} for name in extra)
    plan = tmp_path / "flat.json"
    plan.write_text(json.dumps(flat), encoding="utf-8")
    output = run(tmp_path, CART, SHIPPING, plan=plan, code=1, summary_only=True)
    assert read(tmp_path / "summary.json")["missing"] == extra
    assert "-test-enumeration-style hierarchical" in output
    assert "CheckoutTests" not in output


def test_hierarchy_keeps_top_level_and_nested_tests(tmp_path: Path) -> None:
    target = read(TREE)["values"][0]["children"][0]
    target["children"].extend(
        [
            {"kind": "test", "name": "standaloneTest()"},
            {"kind": "test", "name": "plainSelector"},
            {
                "kind": "class",
                "name": "Payments",
                "children": [
                    {
                        "kind": "suite",
                        "name": "Cards",
                        "children": [{"kind": "test", "name": "accepts(name:)"}],
                    }
                ],
            },
        ]
    )
    run(tmp_path, CART, SHIPPING, plan=tree_plan(tmp_path, target), code=1)
    assert read(tmp_path / "summary.json")["missing"] == [
        "CheckoutTests/Payments/Cards/accepts(name:)",
        "CheckoutTests/plainSelector",
        "CheckoutTests/standaloneTest()",
    ]


def test_hierarchy_respects_disabled_suites_and_methods(tmp_path: Path) -> None:
    target = read(TREE)["values"][0]["children"][0]
    cart, shipping = target["children"]
    cart["disabled"] = True
    shipping["children"][0]["disabled"] = True
    plan = tree_plan(tmp_path, target)
    summary = verify_xcode(plan, 1, [SHIPPING])
    assert summary.expected == 1
    assert summary.unexpected == ["CheckoutTests/ShippingTests/paidShipping(cents:)"]
    assert summary.missing == []


@pytest.mark.parametrize(
    "invalid",
    [
        {"kind": "unknown", "name": "Unknown"},
        {"kind": "test", "name": "hidden()", "disabled": "false"},
        {"kind": "test", "name": "hidden()", "children": [{}]},
        {"kind": "class", "name": "Malformed", "children": None},
        {"kind": "test", "name": "Duplicate/selector"},
    ],
)
def test_bad_hierarchy_cannot_hide_a_test(tmp_path: Path, invalid: dict) -> None:
    target = read(TREE)["values"][0]["children"][0]
    target["children"].append(invalid)
    run(tmp_path, CART, SHIPPING, plan=tree_plan(tmp_path, target), code=2)
    assert not (tmp_path / "summary.json").exists()


def test_hierarchy_requires_an_enabled_test(tmp_path: Path) -> None:
    target = read(TREE)["values"][0]["children"][0]
    target["disabled"] = True
    plan = tree_plan(tmp_path, target)
    run(tmp_path, CART, SHIPPING, plan=plan, code=2)
    assert not (tmp_path / "summary.json").exists()


def test_reject_mixed_plan_formats(tmp_path: Path) -> None:
    tree = read(TREE)
    tree["values"][0].update(read(PLAN)["values"][0])
    plan = tmp_path / "mixed.json"
    plan.write_text(json.dumps(tree), encoding="utf-8")
    run(tmp_path, CART, SHIPPING, plan=plan, code=2)
    assert not (tmp_path / "summary.json").exists()


def test_repeated_results_cannot_hide_extra_jobs(tmp_path: Path) -> None:
    output = run(tmp_path, DRIFT, "--results", CART, SHIPPING, code=2)
    assert "More result paths than expected shards" in output
    summary = read(tmp_path / "summary.json")
    assert summary["status"] == "incomplete"
    assert summary["missing"] == []


def test_repeated_results_keep_shard_order(tmp_path: Path) -> None:
    run(tmp_path, CART, "--results", SHIPPING)
    assert read(tmp_path / "summary.json")["status"] == "passed"
    output = run(tmp_path, CART, "--results", tmp_path / "lost.json", code=2)
    assert "Shard 2: cannot read result" in output


def test_swift_testing_ui_jobs_detect_a_repeated_selection(tmp_path: Path) -> None:
    plan = UI_EXPORTS / "plan.json"
    first = UI_EXPORTS / "empty.json"
    run(tmp_path, first, UI_EXPORTS / "add.json", plan=plan)
    control = read(tmp_path / "summary.json")
    assert control["status"] == "passed"
    assert control["expected"] == control["unique"] == 2

    run(tmp_path, first, UI_EXPORTS / "repeat.json", plan=plan, code=1)
    overlap = read(tmp_path / "summary.json")
    assert overlap["status"] == "mismatch"
    assert overlap["outcomes"] == control["outcomes"] == {"passed": 2}
    assert overlap["recorded"] == 2 and overlap["unique"] == 1
    assert overlap["missing"] == ["CartUITests/AddItem/tapAddsItem()"]
    assert overlap["duplicates"] == {"CartUITests/EmptyCart/startsEmpty()": [1, 2]}


def test_equal_totals_hide_a_missing_test_and_a_duplicate(tmp_path: Path) -> None:
    missing = "CheckoutTests/ShippingTests/threshold()"
    duplicate = "CheckoutTests/CartTests/testTwoItems()"
    warning = run(tmp_path, CART, DRIFT, strict=False)
    assert missing in warning and duplicate in warning
    output = run(tmp_path, CART, DRIFT, code=1, summary_only=True)
    summary = read(tmp_path / "summary.json")
    assert summary["status"] == "mismatch"
    assert summary["recorded"] == 4 and summary["unique"] == 3
    assert summary["missing"] == [missing]
    assert summary["duplicates"] == {duplicate: [1, 2]}
    markdown = (tmp_path / "summary.md").read_text(encoding="utf-8")
    assert "xcodebuild" in markdown
    for text in (output, markdown):
        assert "MISMATCH" in text
        assert "CheckoutTests" not in text


def test_failed_and_skipped_tests_still_count_as_attempts(tmp_path: Path) -> None:
    cart = read(CART)
    root = cart["testNodes"][0]
    bundle = root["children"][0]
    suite = bundle["children"][0]
    root["result"] = bundle["result"] = suite["result"] = "Failed"
    first, second = suite["children"]
    first["result"] = "Failed"
    second["result"] = "Skipped"
    path = tmp_path / "failed.json"
    path.write_text(json.dumps(cart), encoding="utf-8")
    run(tmp_path, path, SHIPPING)
    summary = read(tmp_path / "summary.json")
    assert summary["status"] == "passed"
    assert summary["outcomes"] == {"failed": 1, "skipped": 1, "passed": 2}


def assert_incomplete(project: Path, *reports: Path) -> None:
    run(project, *reports, code=2)
    summary = read(project / "summary.json")
    assert summary["status"] == "incomplete"
    assert summary["errors"] and summary["missing"] == []
    assert "unknown" in (project / "summary.md").read_text(encoding="utf-8")


def test_missing_reused_and_unreadable_reports_are_incomplete(tmp_path: Path) -> None:
    assert_incomplete(tmp_path, CART)
    assert_incomplete(tmp_path, CART, CART)
    broken = tmp_path / "broken.json"
    assert_incomplete(tmp_path, CART, broken)
    broken.write_text("{", encoding="utf-8")
    assert_incomplete(tmp_path, CART, broken)


@pytest.mark.parametrize(
    ("section", "key", "value"),
    [
        ("testNodes", "name", "OtherPlan"),
        ("devices", "osVersion", "17.0"),
        ("testPlanConfigurations", "configurationName", "OtherConfiguration"),
        ("testNodes", "children", []),
    ],
)
def test_incompatible_or_empty_reports_are_incomplete(
    tmp_path: Path, section: str, key: str, value: str | list
) -> None:
    shipping = read(SHIPPING)
    shipping[section][0][key] = value
    altered = tmp_path / "altered.json"
    altered.write_text(json.dumps(shipping), encoding="utf-8")
    assert_incomplete(tmp_path, CART, altered)


def test_xcode_repetitions_do_not_collapse_to_one_pass(tmp_path: Path) -> None:
    cart = read(CART)
    suite = cart["testNodes"][0]["children"][0]["children"][0]
    suite["children"][0]["children"] = [
        {"nodeType": "Repetition", "name": f"Repetition {i}", "result": "Passed"}
        for i in (1, 2)
    ]
    repeated = tmp_path / "repeated.json"
    repeated.write_text(json.dumps(cart), encoding="utf-8")
    assert_incomplete(tmp_path, repeated, SHIPPING)


def grouped_arguments() -> tuple[dict, list[dict]]:
    report = read(SHIPPING)
    case = report["testNodes"][0]["children"][0]["children"][0]["children"][1]
    prefix = case["nodeIdentifierURL"] + "?args="
    arguments = []
    for label, keys in [("0 bytes", "a"), ("2 bytes", "bc"), ("4 bytes", "de")]:
        group = {"name": label, "nodeType": "Arguments", "result": "Passed"}
        if len(keys) == 1:
            group["nodeIdentifierURL"] = prefix + keys * 64
        else:
            group["children"] = [
                {
                    "nodeType": "Repetition",
                    "nodeIdentifier": "0",
                    "nodeIdentifierURL": prefix + key * 64,
                    "result": "Passed",
                }
                for key in keys
            ]
        arguments.append(group)
    case["children"] = arguments
    return report, arguments


def test_distinct_swift_arguments_with_matching_labels_count_once(
    tmp_path: Path,
) -> None:
    report, _ = grouped_arguments()
    path = tmp_path / "grouped.json"
    path.write_text(json.dumps(report), encoding="utf-8")
    run(tmp_path, CART, path)
    summary = read(tmp_path / "summary.json")
    assert summary["recorded"] == summary["unique"] == 4
    assert summary["outcomes"] == {"passed": 4}


@pytest.mark.parametrize(
    "change",
    [
        "iteration",
        "group-iteration",
        "retry",
        "same",
        "across",
        "single",
        "foreign",
        "bare-hash",
        "no-url",
        "nested",
        "unfinished",
    ],
)
def test_ambiguous_argument_runs_stay_incomplete(tmp_path: Path, change: str) -> None:
    report, arguments = grouped_arguments()
    siblings = arguments[1]["children"]
    item = siblings[0]
    if change == "iteration":
        item["nodeIdentifierURL"] += "&i=1"
    elif change == "group-iteration":
        arguments[1]["nodeIdentifierURL"] = item["nodeIdentifierURL"] + "&i=1"
    elif change == "retry":
        item["nodeIdentifier"] = "1"
    elif change == "same":
        item["nodeIdentifierURL"] = siblings[1]["nodeIdentifierURL"]
    elif change == "across":
        item["nodeIdentifierURL"] = arguments[0]["nodeIdentifierURL"]
    elif change == "single":
        siblings.pop()
    elif change == "foreign":
        item["nodeIdentifierURL"] = item["nodeIdentifierURL"].replace(
            "paidShipping", "other"
        )
    elif change == "bare-hash":
        item["nodeIdentifierURL"] = "b" * 64
    elif change == "no-url":
        del item["nodeIdentifierURL"]
    elif change == "nested":
        item["children"] = [{"nodeType": "Test Case Run"}]
    elif change == "unfinished":
        item["result"] = "Unknown"
    path = tmp_path / "repeat.json"
    path.write_text(json.dumps(report), encoding="utf-8")
    assert_incomplete(tmp_path, CART, path)


def test_empty_enumeration_cannot_leave_stale_success(tmp_path: Path) -> None:
    run(tmp_path, CART, SHIPPING)
    plan = read(PLAN)
    plan["values"][0]["enabledTests"] = []
    empty = tmp_path / "empty.json"
    empty.write_text(json.dumps(plan), encoding="utf-8")
    run(tmp_path, CART, SHIPPING, plan=empty, code=2)
    assert not (tmp_path / "summary.json").exists()
    assert not (tmp_path / "summary.md").exists()


def test_summaries_cannot_create_or_modify_result_bundles(tmp_path: Path) -> None:
    bundle = tmp_path / "First.xcresult"
    output = tmp_path / "first.xcresult" / "summary.json"
    with pytest.raises(ValueError, match="outside"):
        prepare_summaries([bundle], output, None)
    assert not bundle.exists()
    bundle.mkdir()
    with pytest.raises(ValueError, match="outside"):
        prepare_summaries([bundle], None, bundle / "summary.md")
    assert not list(bundle.iterdir())


def test_identical_method_names_in_separate_targets(tmp_path: Path) -> None:
    plan = read(PLAN)
    enabled = plan["values"][0]["enabledTests"]
    enabled[2:] = [
        {"identifier": case["identifier"].replace("CheckoutTests/", "OtherTests/")}
        for case in enabled[:2]
    ]
    other = read(CART)
    other["devices"][0]["deviceId"] = "another-machine"
    bundle = other["testNodes"][0]["children"][0]
    bundle["name"] = "OtherTests"
    bundle.pop("nodeIdentifierURL")
    for node in bundle["children"][0]["children"]:
        node.pop("nodeIdentifierURL")
    new_plan, result = tmp_path / "plan.json", tmp_path / "other.json"
    new_plan.write_text(json.dumps(plan), encoding="utf-8")
    result.write_text(json.dumps(other), encoding="utf-8")
    assert verify_xcode(new_plan, 2, [CART, result]).status == "passed"


def test_bundle_reader_handles_spaces_and_errors(tmp_path: Path, monkeypatch) -> None:
    bundle = tmp_path / "UI tests.xcresult"
    bundle.mkdir()

    def export(command, **kwargs):
        assert command == [
            "xcrun",
            "xcresulttool",
            "get",
            "test-results",
            "tests",
            "--path",
            str(bundle.resolve()),
        ]
        return subprocess.CompletedProcess(command, 0, stdout=CART.read_bytes())

    monkeypatch.setattr(subprocess, "run", export)
    assert verify_xcode(PLAN, 2, [bundle, SHIPPING]).status == "passed"

    def unavailable(*args, **kwargs):
        raise FileNotFoundError

    monkeypatch.setattr(subprocess, "run", unavailable)
    summary = verify_xcode(PLAN, 2, [bundle, SHIPPING])
    assert summary.status == "incomplete" and not summary.missing


def test_standalone_archive_runs_without_site_packages(tmp_path: Path) -> None:
    script = EXPORTS.parents[2] / "scripts" / "build_xcode.py"
    subprocess.run([sys.executable, "-IS", str(script)], cwd=tmp_path, check=True)
    result = subprocess.run(
        [
            sys.executable,
            "-IS",
            "dist/shardproof-xcode.pyz",
            "--plan",
            str(PLAN),
            "--shards",
            "2",
            "--results",
            str(CART),
            str(DRIFT),
            "--strict",
        ],
        cwd=tmp_path,
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1 and "MISMATCH" in result.stdout, result.stderr
    replay = subprocess.run(
        [sys.executable, "-IS", "dist/shardproof-xcode.pyz", "--demo"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    )
    assert "31 unique tests" in replay.stdout
    assert "30" in replay.stdout and "MISMATCH" in replay.stdout
    assert "testHorizontalVerticalEdges()" in replay.stdout
    assert "testHorizontalVerticalDirectionalEdges()" in replay.stdout


def test_xcode_plan_removal_before_running_jobs(tmp_path: Path) -> None:
    plans = EXAMPLES / "plans"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest_shardproof",
            "xcode",
            "--compare-plans",
            str(plans / "base.xctestplan"),
            str(plans / "current.xctestplan"),
            "--strict",
            "--json",
            "changes.json",
            "--markdown",
            "changes.md",
        ],
        cwd=tmp_path,
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 1, result.stdout + result.stderr
    assert "MISMATCH" in result.stdout
    assert "CartTests/testCheckout()" in result.stdout
    detail = read(tmp_path / "changes.json")
    assert detail["format"] == "shardproof.xcode.plan.v1"
    assert detail["status"] == "mismatch"
    assert detail["base_selectors"] == 2 and detail["current_selectors"] == 1
    assert detail["added"] == []
    (removed,) = detail["removed"]
    assert removed["target"] == "ShopTests"
    assert removed["selector"] == "CartTests/testCheckout()"
    markdown = (tmp_path / "changes.md").read_text(encoding="utf-8")
    assert "MISMATCH" in markdown and "CartTests" not in markdown
