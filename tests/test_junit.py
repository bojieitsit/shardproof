import hashlib
import json
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

import pytest

from pytest_shardproof.artifacts import Manifest

CASE = '<testcase classname="cart.Checkout" name="pays[1]"/>'
REPORT = f"<testsuite>{CASE}</testsuite>"
PLAN = ("--pytest-collection=collected.txt", "--shards=2")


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


@pytest.fixture
def planned(tmp_path: Path) -> Path:
    (tmp_path / "left.xml").write_text(REPORT, encoding="utf-8")
    (tmp_path / "right.xml").write_text(REPORT.replace("[1]", "[2]"), encoding="utf-8")
    (tmp_path / "collected.txt").write_text(
        "cart.py::Checkout::pays[1]\ncart.py::Checkout::pays[2]\n"
        "cart.py::Checkout::pays[private::3/4]\n\n3 tests collected in 0.02s\n",
        encoding="utf-8",
    )
    return tmp_path


@pytest.mark.parametrize("expected,delta", [(3, -1), (1, 1)])
def test_expected_count_compares_unique_ids_without_a_plan(
    planned: Path, expected: int, delta: int
) -> None:
    args = ("*.xml", "--shards=2", f"--expected-count={expected}")
    assert "Warning only" in run(planned, *args)
    output = run(planned, *args, "--strict", code=1)
    result = read(planned)
    assert result["format"] == "shardproof.junit.count.v1"
    assert result["status"] == "mismatch" and result["duplicates"] == []
    assert result["expected"] == expected and result["count_delta"] == delta
    assert result["missing"] is result["unexpected"] is None
    assert "unknown" in output


def test_expected_count_allows_repeats_but_still_flags_overlap(planned: Path) -> None:
    args = ("*.xml", "--shards=2", "--expected-count=2", "--strict", "--summary-only")
    (planned / "left.xml").write_text(REPORT.replace(CASE, CASE * 2), encoding="utf-8")
    run(planned, *args)
    result = read(planned)
    assert result["status"] == "passed" and result["recorded"] == 3
    assert result["unique"] == 2 and result["count_delta"] == 0
    (planned / "left.xml").write_text(
        REPORT.replace(CASE, CASE + CASE.replace("[1]", "[2]")), encoding="utf-8"
    )
    output = run(planned, *args, code=1)
    result = read(planned)
    assert result["count_delta"] == 0 and result["duplicates"]
    assert "pays" not in output + (planned / "summary.md").read_text(encoding="utf-8")


def test_expected_count_requires_a_positive_integer_and_a_shard_count(
    planned: Path,
) -> None:
    run(planned, "*.xml", "--expected-count=2", code=2)
    for value in ("0", "-1", "1.5"):
        run(planned, "*.xml", "--shards=2", f"--expected-count={value}", code=2)
    for source in (PLAN[0], "--manifest=plan.json"):
        output = run(
            planned, "*.xml", "--shards=2", "--expected-count=2", source, code=2
        )
        assert "--expected-count" in output and source.split("=")[0] in output


@pytest.mark.parametrize(
    "bad",
    [
        None,
        "<testsuite>",
        REPORT.replace("<testsuite>", '<testsuite tests="2">'),
        REPORT.replace("/>", '><error message="collection failure"/></testcase>'),
    ],
)
def test_incomplete_reports_have_no_count_delta(planned: Path, bad: str | None) -> None:
    if bad is not None:
        (planned / "right.xml").write_text(bad, encoding="utf-8")
    shards = 3 if bad is None else 2
    run(planned, "*.xml", f"--shards={shards}", "--expected-count=2", code=2)
    result = read(planned)
    assert result["status"] == "incomplete" and result["errors"]
    assert result["count_delta"] is result["missing"] is result["unexpected"] is None


def test_standalone_expected_count_includes_skipped_and_failed_cases(
    planned: Path,
) -> None:
    script = Path(__file__).resolve().parents[1] / "scripts" / "build_junit.py"
    subprocess.run([sys.executable, "-IS", str(script)], cwd=planned, check=True)
    for filename, tag in (("left.xml", "failure"), ("right.xml", "skipped")):
        path = planned / filename
        xml = path.read_text(encoding="utf-8").replace("/>", f"><{tag}/></testcase>")
        path.write_text(xml, encoding="utf-8")
    run(
        planned,
        "*.xml",
        "--expected-count=2",
        "--shards=2",
        "--strict",
        standalone=True,
    )
    result = read(planned)
    assert result["status"] == "passed" and result["count_delta"] == 0
    assert result["outcomes"] == {"failed": 1, "skipped": 1}


def test_missing_without_overlap(planned: Path) -> None:
    args = ("*.xml", *PLAN)
    output = run(planned, *args)
    result = read(planned)
    assert "private::3/4" in output and "Warning only" in output
    assert result["format"] == "shardproof.junit.pytest.v1"
    assert result["missing"] == ["cart.py::Checkout::pays[private::3/4]"]
    assert result["unexpected"] == result["duplicates"] == []
    output = run(planned, *args, "--summary-only", "--strict", code=1)
    assert "private" not in output + (planned / "summary.md").read_text(
        encoding="utf-8"
    )


COUNT_PLANS = ("*.xml", "--count-plans", "*.plan.json", "--shards=2", "--strict")


@pytest.fixture
def paired(planned: Path) -> Path:
    context = {
        "revision": "a" * 40,
        "python": "CPython-3.14.0",
        "pytest": "9.0.0",
        "platform": "Linux-x86_64",
        "markers": "private_marker",
        "keywords": "private_case",
        "ci_run": "501",
        "ci_attempt": "1",
    }
    plan = {"format": "shardproof.junit.plan.v1", "expected": 2, "context": context}
    (planned / "a.plan.json").write_text(json.dumps(plan), encoding="utf-8")
    for shard, xml in enumerate(("right.xml", "left.xml"), 1):
        meta = {
            "format": "shardproof.junit.sidecar.v1",
            "context": context,
            "shard": shard,
            "shards": 2,
            "xml_sha256": hashlib.sha256((planned / xml).read_bytes()).hexdigest(),
        }
        (planned / f"{xml}.json").write_text(json.dumps(meta), encoding="utf-8")
    return planned


def test_standalone_grouped_counts_and_private_summary(paired: Path) -> None:
    script = Path(__file__).resolve().parents[1] / "scripts" / "build_junit.py"
    subprocess.run([sys.executable, "-IS", str(script)], cwd=paired, check=True)
    run(paired, *COUNT_PLANS, standalone=True)
    group = read(paired)["groups"][0]
    assert group["status"] == "passed" and group["unique"] == 2
    assert group["reports"] == ["right.xml", "left.xml"]
    path = paired / "a.plan.json"
    plan = json.loads(path.read_text(encoding="utf-8"))
    plan["expected"] = 3
    path.write_text(json.dumps(plan), encoding="utf-8")
    output = run(paired, *COUNT_PLANS, "--summary-only", code=1, standalone=True)
    summary = read(paired)
    assert summary["format"] == "shardproof.junit.groups.v1"
    assert summary["status"] == "mismatch"
    assert summary["groups"][0]["count_delta"] == -1
    public = output + (paired / "summary.md").read_text(encoding="utf-8")
    assert "private" not in public and "pays" not in public
    assert "Warning only" in run(paired, *COUNT_PLANS[:-1])


@pytest.mark.parametrize(
    "key",
    [
        "revision",
        "python",
        "pytest",
        "platform",
        "markers",
        "keywords",
        "ci_run",
        "ci_attempt",
    ],
)
def test_incompatible_sidecar_cannot_establish_a_gap(paired: Path, key: str) -> None:
    path = paired / "left.xml.json"
    sidecar = json.loads(path.read_text(encoding="utf-8"))
    sidecar["context"][key] = "different-private-value"
    path.write_text(json.dumps(sidecar), encoding="utf-8")
    output = run(paired, *COUNT_PLANS, "--summary-only", code=2)
    assert key in output and "private" not in output
    summary = read(paired)
    assert summary["status"] == "incomplete"
    group = summary["groups"][0]
    assert group["count_delta"] is group["missing"] is group["unexpected"] is None


@pytest.mark.parametrize(
    "change",
    [{"shard": 1}, {"shard": True}, {"shards": 3}, {"format": "old"}, {"context": {}}],
)
def test_invalid_shard_metadata(paired: Path, change: dict) -> None:
    path = paired / "left.xml.json"
    meta = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps({**meta, **change}), encoding="utf-8")
    run(paired, *COUNT_PLANS, code=2)
    assert read(paired)["groups"][0]["count_delta"] is None


def test_sidecar_is_required_and_bound_to_the_xml(paired: Path) -> None:
    xml = paired / "left.xml"
    xml.write_text(REPORT.replace("[1]", "[7]"), encoding="utf-8")
    assert "XML" in run(paired, *COUNT_PLANS, code=2)
    (paired / "left.xml.json").unlink()
    run(paired, *COUNT_PLANS, code=2)
    assert read(paired)["status"] == "incomplete"


def test_group_counts_keep_overlap_and_guard_inputs(paired: Path) -> None:
    xml = paired / "left.xml"
    xml.write_text(
        REPORT.replace(CASE, CASE + CASE.replace("[1]", "[2]")), encoding="utf-8"
    )
    meta = paired / "left.xml.json"
    sidecar = json.loads(meta.read_text(encoding="utf-8"))
    sidecar["xml_sha256"] = hashlib.sha256(xml.read_bytes()).hexdigest()
    meta.write_text(json.dumps(sidecar), encoding="utf-8")
    run(paired, *COUNT_PLANS, code=1)
    group = read(paired)["groups"][0]
    assert group["count_delta"] == 0 and group["duplicates"][0]["shards"] == [1, 2]
    for name in ("left.xml.json", "a.plan.json"):
        before = (paired / name).read_bytes()
        run(paired, *COUNT_PLANS, f"--json={name}", code=2)
        assert (paired / name).read_bytes() == before


def test_duplicate_and_invalid_count_plans(paired: Path) -> None:
    plan = (paired / "a.plan.json").read_text(encoding="utf-8")
    extra = paired / "b.plan.json"
    extra.write_text(plan, encoding="utf-8")
    run(paired, *COUNT_PLANS, code=2)
    assert read(paired)["groups"][0]["count_delta"] is None
    extra.write_text('{"format": "invalid"}', encoding="utf-8")
    run(paired, *COUNT_PLANS, code=2)
    assert read(paired)["status"] == "incomplete"
    run(paired, "*.xml", "--count-plans=a.plan.json", code=2)
    run(paired, *COUNT_PLANS, "--expected-count=2", code=2)


def test_unexpected_without_missing(planned: Path) -> None:
    (planned / "collected.txt").write_text(
        "cart.py::Checkout::pays[1]\ncart.py::Checkout::pays[2]\n"
        "2/5 tests collected (3 deselected) in 0.02s\n",
        encoding="utf-8",
    )
    (planned / "left.xml").write_text(
        REPORT.replace(CASE, CASE + CASE.replace("[1]", "[extra]")), encoding="utf-8"
    )
    output = run(planned, "*.xml", *PLAN, "--strict", code=1)
    assert "extra" in output
    assert read(planned)["missing"] == []
    assert read(planned)["unexpected"] == [
        {"classname": "cart.Checkout", "name": "pays[extra]", "shards": [1]}
    ]


@pytest.mark.parametrize(
    "collection",
    [
        "",
        "cart.py::Checkout::pays[1]\n",
        "cart.py::Checkout::pays[1]\n2 tests collected in 0.01s",
        "cart.py::Checkout::pays[1]\n1 test collected, 1 error in 0.01s",
        "cart.py::Checkout::pays[1]\n1/3 tests collected (1 deselected) in 0.01s",
        "cart.py::Checkout::pays[1]\ncart.py::Checkout::pays[1]\n2 tests collected in 0.01s",
        "cart.py::Checkout::pays[1]\ncart/Checkout.py::pays[1]\n2 tests collected in 0.01s",
        "cart.py::Checkout::pays[1]\ncart.py::Checkout::pays[2\n2 tests collected in 0.01s",
        (
            "cart.py::Checkout::pays[1]\ncart.py::Checkout::pays[2]\n"
            "cart.py::Checkout::pays[\uffff]\n3 tests collected in 0.01s"
        ),
    ],
)
def test_incomplete_or_ambiguous_collection(planned: Path, collection: str) -> None:
    (planned / "collected.txt").write_text(collection, encoding="utf-8")
    output = run(planned, "*.xml", *PLAN, "--summary-only", code=2)
    result = read(planned)
    assert "pays" not in output
    assert result["status"] == "incomplete" and result["errors"]
    assert result["missing"] is result["unexpected"] is None


@pytest.mark.parametrize(
    "bad",
    [
        "<testsuite>",
        REPORT.replace("<testsuite>", '<testsuite tests="2">'),
        REPORT.replace("cart.", "custom.cart."),
        REPORT.replace(CASE, CASE + '<testcase classname="" name="missing.py"/>'),
        REPORT.replace(
            CASE,
            CASE + '<testcase classname="pytest" name="internal"><error/></testcase>',
        ),
    ],
)
def test_incompatible_xml_never_establishes_missing_tests(
    planned: Path, bad: str
) -> None:
    (planned / "right.xml").write_text(bad, encoding="utf-8")
    output = run(planned, "*.xml", *PLAN, code=2)
    assert "unknown" in output
    result = read(planned)
    assert result["expected"] == 3 and result["status"] == "incomplete"
    assert result["missing"] is result["unexpected"] is None


def test_plan_requires_all_jobs_and_protects_the_input(planned: Path) -> None:
    run(planned, "*.xml", PLAN[0], code=2)
    assert read(planned)["missing"] is None
    run(planned, "*.xml", PLAN[0], "--shards=3", code=2)
    assert read(planned)["missing"] is None
    path = planned / "collected.txt"
    before = path.read_bytes()
    run(planned, "*.xml", *PLAN, "--json=collected.txt", code=2)
    assert path.read_bytes() == before


def test_manifest_provides_the_shard_count_to_the_standalone_checker(
    planned: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = Path(__file__).resolve().parents[1] / "scripts" / "build_junit.py"
    subprocess.run([sys.executable, "-IS", str(script)], cwd=planned, check=True)
    monkeypatch.chdir(planned)
    plan = Manifest.create(
        2, ["cart.py::Checkout::pays[1]", "cart.py::Checkout::pays[2]"]
    )
    Path("plan.json").write_text(json.dumps(asdict(plan)), encoding="utf-8")
    args = ("*.xml", "--manifest=plan.json", "--strict")
    run(planned, *args, standalone=True)
    result = read(planned)
    assert result["shards"] == result["expected"] == 2
    assert result["missing"] == [] and result["status"] == "passed"
    run(planned, *args, "--shards=3", standalone=True, code=2)
    assert read(planned)["missing"] is None
    Path("left.xml").unlink()
    run(planned, *args, standalone=True, code=2)
    assert read(planned)["missing"] is None
