import json
import subprocess
import sys
from pathlib import Path

import pytest

from pytest_shardproof.artifacts import report_paths
from pytest_shardproof.diff import compare_runs

ROOT = Path(__file__).resolve().parents[1]
JUNIT = ROOT / "examples/diff"
XCODE = ROOT / "examples/ios/exports"
BASE = JUNIT / "base.xml"
CURRENT = JUNIT / "current.xml"
CASE = '<testcase classname="Cart" name="pay"/>'
SKIP = '<testcase classname="Cart" name="pay"><skipped/></testcase>'


def xml(path, rows, attributes=""):
    path.write_text(f"<testsuite {attributes}>{rows}</testsuite>", encoding="utf-8")
    return path


def run(tmp_path, *args, code=0, standalone=False):
    cli = (
        ["-IS", "dist/shardproof-diff.pyz"]
        if standalone
        else ["-m", "pytest_shardproof", "diff"]
    )
    result = subprocess.run(
        [
            sys.executable,
            *cli,
            *map(str, args),
            "--json=diff.json",
            "--markdown=diff.md",
        ],
        cwd=tmp_path,
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    output = result.stdout + result.stderr
    assert result.returncode == code, output
    assert "Traceback" not in output
    return output


def detail(tmp_path):
    return json.loads((tmp_path / "diff.json").read_text(encoding="utf-8"))


def assert_unknown(result):
    assert result["status"] == "incomplete" and result["errors"]
    for field in ("base_unique", "current_unique", "missing", "added", "newly_skipped"):
        assert result[field] is None


def test_single_job_warning_and_strict_rewrite_private_outputs(tmp_path):
    args = ("junit", "--base", BASE, "--current", CURRENT)
    output = run(tmp_path, *args)
    assert "Warning only" in output and "testRefund" in output and "testTax" in output
    hidden = run(tmp_path, *args, "--strict", "--summary-only", code=1)
    summary = (tmp_path / "diff.md").read_text(encoding="utf-8")
    assert "| Newly skipped | 1 |" in summary and "| Missing | 1 |" in summary
    assert "Cart" not in summary + hidden and "testRefund" not in summary + hidden
    assert detail(tmp_path) == {
        "format": "shardproof.diff.v1",
        "status": "mismatch",
        "runner": "junit",
        "base_unique": 3,
        "current_unique": 4,
        "missing": [{"classname": "Cart", "name": "testRefund"}],
        "added": [
            {"classname": "Cart", "name": "testSearch"},
            {"classname": "Cart", "name": "testSort"},
        ],
        "newly_skipped": [{"classname": "Cart", "name": "testTax"}],
        "warnings": [],
        "errors": [],
    }


def test_additions_and_recovery_only_pass_even_with_test_failures(tmp_path):
    base = xml(tmp_path / "base.xml", SKIP)
    current = xml(
        tmp_path / "current.xml",
        CASE + '<testcase classname="Cart" name="other"><failure/></testcase>',
    )
    run(tmp_path, "junit", "--base", base, "--current", current, "--strict")
    result = detail(tmp_path)
    assert result["status"] == "passed"
    assert result["missing"] == result["newly_skipped"] == []
    assert result["added"] == [{"classname": "Cart", "name": "other"}]


def test_exact_junit_pairs_keep_parameters_and_separators(tmp_path):
    base = xml(tmp_path / "a", CASE + '<testcase classname="a.b" name="c[1]"/>')
    current = xml(
        tmp_path / "b",
        CASE
        + '<testcase classname="a" name="b.c[1]"/><testcase classname="a.b" name="c[2]"/>',
    )
    result = compare_runs("junit", [base], [current])
    assert result.missing == [("a.b", "c[1]")]
    assert result.added == [("a", "b.c[1]"), ("a.b", "c[2]")]


def test_new_skip_alone_fails_only_if_all_current_records_skip(tmp_path):
    xml(tmp_path / "before1.xml", SKIP)
    xml(tmp_path / "before2.xml", CASE)
    xml(tmp_path / "after1.xml", SKIP)
    xml(tmp_path / "after2.xml", SKIP)
    args = (
        "junit",
        "--base",
        "before*.xml",
        "--current",
        "after1.xml",
        "--current",
        "after2.xml",
        "--reports-per-run=2",
        "--strict",
    )
    run(tmp_path, *args, code=1)
    assert detail(tmp_path)["newly_skipped"] == [{"classname": "Cart", "name": "pay"}]
    xml(tmp_path / "after1.xml", CASE)
    run(tmp_path, *args)
    assert detail(tmp_path)["newly_skipped"] == []
    xml(tmp_path / "before2.xml", SKIP)
    xml(tmp_path / "after1.xml", SKIP)
    run(tmp_path, *args)
    assert detail(tmp_path)["status"] == "passed"


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "<testsuite/>",
        f"<testsuite>{CASE}",
        f'<testsuite>{CASE}<testcase classname="Cart" name="testPay" status="pending"/></testsuite>',
        f'<testsuite>{CASE}<testcase classname="" name="module.py"><error/></testcase></testsuite>',
        f'<testsuite>{CASE}<testcase classname="ci" name="module"><error message="collection failure"/></testcase></testsuite>',
        f'<testsuite>{CASE}<testcase classname="pytest" name="internal"><error/></testcase></testsuite>',
        f'<testsuite>{CASE}<testcase classname="pytest" name="internal" result="error"/></testsuite>',
        f"<!DOCTYPE testsuite><testsuite>{CASE}</testsuite>",
    ],
)
def test_bad_input_never_reports_partial_differences(tmp_path, bad):
    base = xml(tmp_path / "base", CASE)
    current = tmp_path / "now"
    current.write_text(bad, encoding="utf-8")
    assert_unknown(compare_runs("junit", [base], [current]).detail())


def test_junit_counter_override_is_explicit_and_visible(tmp_path):
    base = xml(tmp_path / "base", CASE, 'tests="2"')
    current = xml(tmp_path / "current", CASE)
    args = ("junit", "--base", base, "--current", current)
    run(tmp_path, *args, code=2)
    assert_unknown(detail(tmp_path))
    output = run(tmp_path, *args, "--allow-count-mismatch", "--strict")
    assert detail(tmp_path)["warnings"] and "WARNING" in output
    assert "Suite counts" in (tmp_path / "diff.md").read_text(encoding="utf-8")


def test_missing_paths_and_wrong_report_counts_clear_stale_results(tmp_path):
    args = ("junit", "--base", BASE, "--current", CURRENT)
    run(tmp_path, *args)
    for extra in (
        ("--current", "missing*.xml"),
        ("--reports-per-run=2",),
        ("--base", BASE),
    ):
        run(tmp_path, *args, *extra, code=2)
        assert_unknown(detail(tmp_path))
        assert "| Missing | unknown |" in (tmp_path / "diff.md").read_text(
            encoding="utf-8"
        )


def test_inputs_are_separate_and_comparable(tmp_path):
    first = xml(tmp_path / "a.xml", CASE)
    alias = tmp_path / "b.xml"
    alias.hardlink_to(first)
    for path in (first, alias, CURRENT):
        assert_unknown(compare_runs("junit", [first], [path]).detail())
    target = tmp_path / "diff.json"
    target.write_bytes(BASE.read_bytes())
    output = run(tmp_path, "junit", "--base", target, "--current", CURRENT, code=2)
    assert "distinct" in output
    assert target.read_bytes() == BASE.read_bytes()


def test_missing_report_cannot_be_created_by_summary(tmp_path):
    output = run(
        tmp_path,
        "xcode",
        "--base",
        "diff.json",
        "--current",
        XCODE / "cart.json",
        code=2,
    )
    assert "distinct" in output
    assert not (tmp_path / "diff.json").exists()


def test_existing_bundle_name_takes_priority_over_a_glob(tmp_path):
    literal = tmp_path / "run[1].xcresult"
    literal.mkdir()
    (tmp_path / "run1.xcresult").mkdir()
    assert report_paths([str(literal)], recursive=True) == ([literal], [])


@pytest.mark.parametrize("runner", ["xcode", "junit"])
def test_standalone_archive_without_site_packages(tmp_path, runner):
    subprocess.run(
        [sys.executable, "-IS", ROOT / "scripts/build_diff.py"],
        cwd=tmp_path,
        check=True,
        timeout=30,
    )
    base, current = (
        (BASE, CURRENT)
        if runner == "junit"
        else (XCODE / "shipping.json", XCODE / "drift.json")
    )
    run(
        tmp_path,
        runner,
        "--base",
        base,
        "--current",
        current,
        "--strict",
        standalone=True,
        code=1,
    )
    result = detail(tmp_path)
    assert result["runner"] == runner and result["status"] == "mismatch"
    if runner == "xcode":
        assert result["base_unique"] == result["current_unique"] == 2
        assert result["missing"] == ["CheckoutTests/ShippingTests/threshold()"]
        assert result["added"] == ["CheckoutTests/CartTests/testTwoItems()"]
        assert result["newly_skipped"] == []


@pytest.mark.parametrize(
    "section,key",
    [
        ("testNodes", "name"),
        ("testPlanConfigurations", "configurationId"),
        ("devices", "osVersion"),
    ],
)
def test_incompatible_xcode_reports_cannot_produce_a_diff(tmp_path, section, key):
    base = XCODE / "shipping.json"
    other = json.loads(base.read_text(encoding="utf-8"))
    other[section][0][key] = "different"
    current = tmp_path / "other.json"
    current.write_text(json.dumps(other), encoding="utf-8")
    assert_unknown(compare_runs("xcode", [base], [current]).detail())
    assert_unknown(
        compare_runs(
            "xcode",
            [base, current],
            [XCODE / "cart.json", XCODE / "drift.json"],
            reports_per_run=2,
        ).detail()
    )


def test_xcode_skips_use_function_ids_and_ignore_simulator_instance(tmp_path):
    base = XCODE / "shipping.json"
    other = json.loads(base.read_text(encoding="utf-8"))
    other["devices"][0]["deviceId"] = "another-simulator"
    other["testNodes"][0]["children"][0]["children"][0]["children"][0]["result"] = (
        "Skipped"
    )
    current = tmp_path / "current.json"
    current.write_text(json.dumps(other), encoding="utf-8")
    run(tmp_path, "xcode", "--base", base, "--current", current, "--strict", code=1)
    result = detail(tmp_path)
    assert result["newly_skipped"] == ["CheckoutTests/ShippingTests/threshold()"]
    assert result["missing"] == result["added"] == []
