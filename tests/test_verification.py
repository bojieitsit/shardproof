import json
from collections import Counter
from dataclasses import asdict

import pytest

from pytest_shardproof.artifacts import Manifest, read_artifact, write_json
from pytest_shardproof.plugin import _recorded_id
from pytest_shardproof.render import (
    MARKDOWN_FOOTER,
    XCODE_MARKDOWN_FOOTER,
    markdown,
    terminal,
)
from pytest_shardproof.verify import summarize, verify


@pytest.fixture
def plan():
    return Manifest("run", {"revision": "head"}, 1, ["a", "b"])


def report(plan, *nodes):
    return {
        "schema": 1,
        "manifest_sha256": plan.digest(),
        "complete": True,
        "shard": 1,
        "pytest_exit": 0,
        "events": [
            [node, phase, "passed"]
            for node in nodes
            for phase in ("setup", "call", "teardown")
        ],
    }


@pytest.mark.xdist_group("local")
@pytest.mark.xdist_group(name="db")
def test_loadgroup_only_removes_known_scheduling_suffixes(request):
    original = "test.py::test_user[first@second]"
    for suffix in ("@db", "@db_local"):
        assert _recorded_id(request.node, original, original + suffix) == original
    for suffix in ("@changed", "@db@changed", "@db_other", "_changed"):
        changed = original + suffix
        assert _recorded_id(request.node, original, changed) == changed


def test_repeats_are_distinct_from_cross_shard_duplicates(plan):
    result = verify(plan, [report(plan, "a", "a", "other")])
    assert result.status == "mismatch"
    assert result.recorded == 3
    assert result.unique == 2
    assert result.repeats == {"a": [1, 1]}
    assert result.duplicates == {}
    assert result.unexpected == ["other"]
    assert result.missing == ["b"]


def test_shared_summary_preserves_shard_numbers_and_repetitions():
    result = summarize(
        ["a", "b", "c"],
        2,
        {1, 2},
        {"a": [2, 1, 2], "other": [1]},
        Counter(passed=3, skipped=1),
        [],
    )
    assert result.status == "mismatch"
    assert (result.expected, result.recorded, result.unique) == (3, 4, 2)
    assert result.missing == ["b", "c"]
    assert result.unexpected == ["other"]
    assert result.duplicates == {"a": [1, 2]}
    assert result.repeats == {"a": [1, 2, 2]}


def test_shared_summary_suppresses_missing_ids_for_incomplete_results():
    errors = ["Unreadable report"]
    result = summarize(["a", "b"], 3, {2}, {"b": [2]}, Counter(passed=1), errors)
    assert result.status == "incomplete"
    assert result.received == 1
    assert result.errors == ["Unreadable report", "Missing shard reports: 1, 3"]
    assert result.missing == []
    assert errors == ["Unreadable report"]


def test_runner_labels_keep_pytest_defaults_and_xcode_privacy():
    result = summarize(["a", "private-id"], 1, {1}, {"a": [1]}, Counter(failed=1), [])
    assert "Pytest outcomes: 1 failed" in terminal(result)
    assert markdown(result).endswith(MARKDOWN_FOOTER + "\n")
    assert markdown(result, runner="Xcode").endswith(XCODE_MARKDOWN_FOOTER + "\n")
    for output in (
        terminal(result, show_ids=False, runner="Xcode"),
        markdown(result, runner="Xcode"),
    ):
        assert "Xcode outcomes: 1 failed" in output
        assert "pytest" not in output.lower()
        assert "private-id" not in output


@pytest.mark.parametrize(
    "override",
    [
        {"complete": False},
        {"complete": 1},
        {"pytest_exit": 2},
        {"shard": 2},
        {"shard": True},
        {"manifest_sha256": "stale"},
        {"events": []},
        {"events": [["a", "setup", "passed"]]},
        {"events": [["a", "setup", "passed"], ["a", "teardown", "passed"]]},
        {"events": [["a", "setup", "skipped"], ["a", "teardown", "xpassed"]]},
        {"events": [["a", "call", "passed"]]},
        {"events": [["a", "setup", "rerun"]]},
        {"events": [["a", "setup"]]},
    ],
)
def test_bad_reports_do_not_imply_missing_tests(plan, override):
    result = verify(plan, [report(plan, "a") | override])
    assert result.status == "incomplete"
    assert result.errors
    assert not result.missing
    assert "unknown" in markdown(result)


def test_duplicate_report_is_incomplete(plan):
    item = report(plan, "a", "b")
    result = verify(plan, [item, item])
    assert result.status == "incomplete"
    assert not result.duplicates


def test_teardown_does_not_hide_primary_failure(plan):
    item = report(plan, "a", "b")
    item["pytest_exit"] = 1
    item["events"][1][-1] = "failed"
    item["events"][2][-1] = "failed"
    result = verify(plan, [item])
    assert result.status == "passed"
    assert result.recorded == 2
    assert result.outcomes == {"passed": 1, "failed": 1, "teardown_error": 1}


def test_interleaved_workers_preserve_node_ids():
    ids = ["test_p.py::test_order[ø]", "test_p.py::test_order[other]"]
    plan = Manifest("run", {"revision": "head"}, 1, ids)
    item = report(plan, *ids)
    item["events"] = [item["events"][i] for i in (0, 3, 4, 1, 2, 5)]
    assert verify(plan, [item]).status == "passed"


def test_public_summary_hides_test_parameters(plan):
    item = report(plan, "private-value")
    result = verify(plan, [item])
    assert "private-value" in terminal(result)
    assert "private-value" not in markdown(result)
    assert "private-value" not in terminal(result, show_ids=False)


@pytest.mark.parametrize("tests", [[], ["a", "a"], [""], [1]])
def test_invalid_collection_is_rejected(tests):
    with pytest.raises(ValueError):
        Manifest("run", {"revision": "head"}, 1, tests)


@pytest.mark.parametrize(
    "contents", ['{"schema":1,"schema":1}', '{"schema":2}', "{", "[]"]
)
def test_invalid_json_artifacts(tmp_path, contents):
    path = tmp_path / "report.json"
    path.write_text(contents, encoding="utf-8")
    with pytest.raises(ValueError):
        read_artifact(path)


def test_manifest_binding_includes_attempt_and_content(tmp_path):
    plan = Manifest.create(1, ["a"])
    path = tmp_path / "plan.json"
    write_json(path, asdict(plan))
    assert Manifest.load(path).digest() == plan.digest()
    assert Manifest.create(1, ["a"]).digest() != plan.digest()
    path.write_text(json.dumps(asdict(plan) | {"tests": ["b"]}), encoding="utf-8")
    assert Manifest.load(path).digest() != plan.digest()


def test_offline_verification_rejects_another_checkout(plan, monkeypatch):
    monkeypatch.delenv("GITHUB_RUN_ID", raising=False)
    monkeypatch.delenv("GITHUB_RUN_ATTEMPT", raising=False)
    monkeypatch.setattr(
        "pytest_shardproof.artifacts.revision_id", lambda: "different-head"
    )
    with pytest.raises(ValueError, match="revision"):
        plan.check_run()
