import json
import subprocess
import sys
from pathlib import Path

import pytest

CASE = '<testcase classname="cart.Checkout" name="pays[1]"/>'
REPORT = f"<testsuite>{CASE}</testsuite>"


def run(project: Path, *reports: str, code: int = 0, standalone: bool = False) -> str:
    command = (
        ["-IS", "dist/shardproof-junit.pyz"]
        if standalone
        else ["-m", "pytest_shardproof", "junit"]
    )
    result = subprocess.run(
        [
            sys.executable,
            *command,
            "--json=summary.json",
            "--markdown=summary.md",
            "--reports",
            *reports,
        ],
        cwd=project,
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    output = result.stdout + result.stderr
    assert result.returncode == code, output
    assert "Traceback" not in output
    return output


def read(project: Path) -> dict:
    return json.loads((project / "summary.json").read_text(encoding="utf-8"))


def test_identity_is_the_exact_class_and_parameterized_name(tmp_path: Path) -> None:
    (tmp_path / "a.xml").write_text(
        f"""<testsuite>
            {CASE}{CASE}
            <testcase classname="a.b" name="c"/>
            <testcase classname="a::b" name="c"/>
            <testcase classname="" name="module.py"><skipped/></testcase>
            <testcase classname="a" name="c "/>
        </testsuite>""",
        encoding="utf-8",
    )
    (tmp_path / "b.xml").write_text(
        """<testsuites xmlns="urn:junit"><testsuite><testsuite>
            <testcase classname="cart.Checkout" name="pays[2]"/>
            <testcase classname="billing.Checkout" name="pays[1]"/>
            <testcase classname="a" name="b.c"/>
            <testcase classname="a" name="b::c"/>
            <testcase classname="a" name="module.py"/>
            <testcase classname="a" name="c"/>
        </testsuite></testsuite></testsuites>""",
        encoding="utf-8",
    )
    run(tmp_path, "*.xml", "--strict")
    summary = read(tmp_path)
    assert summary["format"] == "shardproof.junit.v1"
    assert summary["status"] == "passed"
    assert summary["reports"] == ["a.xml", "b.xml"]
    assert summary["recorded"] == 12 and summary["unique"] == 11
    assert summary["expected"] is summary["missing"] is summary["unexpected"] is None
    assert summary["duplicates"] == []
    assert summary["repeats"] == [
        {"classname": "cart.Checkout", "name": "pays[1]", "shards": [1, 1]}
    ]


def test_cross_report_overlap_counts_all_outcomes_and_keeps_logs_private(
    tmp_path: Path,
) -> None:
    case = '<testcase classname="private.Class" name="pays[£ &amp; €]">'
    (tmp_path / "one.xml").write_text(
        f"""<testsuite name="one">
            {case}<failure>secret-body</failure></testcase>
            {case}<error message="secret-body"/></testcase>
        </testsuite>""",
        encoding="utf-8",
    )
    (tmp_path / "two.xml").write_text(
        f"""<testsuite name="two">{CASE}
            {case}<skipped/></testcase><system-out>secret-body</system-out>
        </testsuite>""",
        encoding="utf-8",
    )
    args = ("one.xml", "--reports", "two.xml", "--summary-only")
    output = run(tmp_path, *args)
    output += run(tmp_path, *args, "--strict", code=1)
    summary = read(tmp_path)
    assert summary["status"] == "mismatch"
    assert summary["outcomes"] == {"passed": 1, "failed": 1, "error": 1, "skipped": 1}
    key = {"classname": "private.Class", "name": "pays[£ & €]"}
    assert summary["duplicates"] == [{**key, "shards": [1, 2]}]
    assert summary["repeats"] == [{**key, "shards": [1, 1, 2]}]
    output += (tmp_path / "summary.md").read_text(encoding="utf-8")
    assert "private.Class" not in output and "pays" not in output
    assert "secret-body" not in output + json.dumps(summary)


@pytest.mark.parametrize(
    "invalid",
    [
        b"",
        b"<testsuite/>",
        f"<testsuite>{CASE}".encode(),
        f"<other>{REPORT}</other>".encode(),
        f'<testsuite>{CASE}<testcase name="a"/></testsuite>'.encode(),
        f'<testsuite>{CASE}<testcase classname="a" name=" "/></testsuite>'.encode(),
        f"<!DOCTYPE testsuite>{REPORT}".encode("utf-16"),
    ],
)
def test_invalid_reports_contribute_no_partial_rows(
    tmp_path: Path, invalid: bytes
) -> None:
    (tmp_path / "one.xml").write_text(REPORT, encoding="utf-8")
    (tmp_path / "two.xml").write_bytes(invalid)
    run(tmp_path, "one.xml", "two.xml", code=2)
    summary = read(tmp_path)
    assert summary["status"] == "incomplete" and summary["errors"]
    assert summary["recorded"] == summary["unique"] == 1
    assert summary["duplicates"] == [] and summary["missing"] is None


def test_incomplete_or_reused_inputs_cannot_pass(tmp_path: Path) -> None:
    first = tmp_path / "one.xml"
    first.write_text(REPORT, encoding="utf-8")
    (tmp_path / "two.xml").write_text(REPORT, encoding="utf-8")
    run(tmp_path, "one.xml", code=2)
    run(tmp_path, "*.xml", "one.xml", code=2)
    run(tmp_path, "*.xml", "--shards=3", "--strict", code=2)
    (tmp_path / "alias.xml").hardlink_to(first)
    run(tmp_path, "one.xml", "alias.xml", code=2)


def test_standalone_archive_without_site_packages(tmp_path: Path) -> None:
    script = Path(__file__).resolve().parents[1] / "scripts" / "build_junit.py"
    subprocess.run([sys.executable, "-IS", str(script)], cwd=tmp_path, check=True)
    for path in ("one.xml", "two.xml"):
        (tmp_path / path).write_text(REPORT, encoding="utf-8")
    output = run(tmp_path, "*.xml", "--shards=2", "--strict", code=1, standalone=True)
    assert "MISMATCH" in output and "pays[1]" in output and "cart.Checkout" in output
    assert read(tmp_path)["status"] == "mismatch"


def test_mismatched_counters_are_visible_and_log_markup_is_ignored(
    tmp_path: Path,
) -> None:
    (tmp_path / "left.xml").write_text(REPORT, encoding="utf-8")
    (tmp_path / "right.xml").write_text(
        f"""<testsuites tests="5"><testsuite tests="4">
        <testcase classname="b" name="not-run" status="notrun"/>
        <testcase classname="b" name="bad" status="failed"/>
        <testcase classname="b" name="custom" status="pending"/>
        <system-out>{REPORT}</system-out>
        </testsuite></testsuites>""",
        encoding="utf-8",
    )
    output = run(tmp_path, "left.xml", "right.xml", "--strict")
    result = read(tmp_path)
    assert result["duplicates"] == []
    assert result["recorded"] == 4
    assert result["outcomes"] == {"passed": 1, "failed": 1, "skipped": 1, "unknown": 1}
    assert len(result["warnings"]) == 1
    assert "WARNING" in output and "Report 2" in output
    assert "count" in (tmp_path / "summary.md").read_text(encoding="utf-8")


def test_unicode_identifiers_survive_a_limited_console(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PYTHONIOENCODING", "ascii")
    for filename in ("first.xml", "second.xml"):
        (tmp_path / filename).write_text(REPORT.replace("[1]", "[€]"), encoding="utf-8")
    run(tmp_path, "*.xml", "--strict", code=1)
    assert read(tmp_path)["duplicates"][0]["name"] == "pays[€]"


def test_output_cannot_overwrite_an_input_or_unrelated_file(tmp_path: Path) -> None:
    for name in ("left.xml", "right.xml", "summary.json"):
        (tmp_path / name).write_text(REPORT, encoding="utf-8")
    run(tmp_path, "*.xml", code=2)
    run(tmp_path, "*.xml", "--json=left.xml", code=2)
    for name in ("left.xml", "right.xml", "summary.json"):
        assert (tmp_path / name).read_text(encoding="utf-8") == REPORT


def test_recursive_patterns_and_unmatched_globs(tmp_path: Path) -> None:
    for name in ("left", "right"):
        folder = tmp_path / name
        folder.mkdir()
        (folder / "test.xml").write_text(REPORT, encoding="utf-8")
    run(tmp_path, "**/*.xml", "--strict", code=1)
    run(tmp_path, "**/*.xml", "absent*.xml", "--strict", code=2)
    assert read(tmp_path)["status"] == "incomplete"
