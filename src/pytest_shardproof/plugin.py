from pathlib import Path

import pytest

from .artifacts import SCHEMA, Manifest, read_artifact, validate_output, write_json


def pytest_addoption(parser):
    group = parser.getgroup("shardproof", "Test distribution verification")
    group.addoption(
        "--shardproof-manifest", type=Path, help="Manifest from shardproof collect"
    )
    group.addoption(
        "--shardproof-output", type=Path, help="Path to this shard's JSON report"
    )
    group.addoption("--shardproof-shard", type=int, help="One-based shard number")
    group.addoption(
        "--shardproof-count-plan",
        type=Path,
        metavar="PATH",
        help="Save a compact count plan during an unsplit --collect-only run.",
    )
    group.addoption(
        "--shardproof-sidecar",
        action="store_true",
        help="Write selection metadata next to this shard's --junitxml file.",
    )


def pytest_configure(config):
    opts = config.option
    if hasattr(config, "workerinput"):
        if opts.shardproof_manifest is not None:
            config.pluginmanager.register(Worker(config), "shardproof-worker")
        return
    if opts.shardproof_count_plan is not None or opts.shardproof_sidecar:
        from .junit_capture import JUnitCapture

        try:
            capture = JUnitCapture(config)
        except (OSError, ValueError) as error:
            raise pytest.UsageError(f"Shardproof: {error}") from error
        config.pluginmanager.register(capture, "shardproof-junit")
        return
    manifest, output, shard = (
        opts.shardproof_manifest,
        opts.shardproof_output,
        opts.shardproof_shard,
    )
    if manifest is None and output is None and shard is None:
        return
    splits = getattr(opts, "splits", None)
    if shard is None and splits is not None:
        shard = opts.group
    if manifest is None or output is None or shard is None:
        raise pytest.UsageError(
            "Provide --shardproof-manifest, --shardproof-output and --shardproof-shard together"
        )
    base = config.invocation_params.dir
    manifest, output = base / manifest, base / output
    try:
        validate_output(output)
        if manifest.resolve() == output.resolve() or (
            manifest.exists() and output.exists() and manifest.samefile(output)
        ):
            raise ValueError("The manifest and report need separate files")
        if output.exists():
            previous = read_artifact(output)
            if set(previous) != {
                "schema",
                "manifest_sha256",
                "events",
                "shard",
                "complete",
                "pytest_exit",
            }:
                raise ValueError(f"{output}: refusing to overwrite an unrelated file")
            output.unlink()
        if opts.collectonly:
            raise ValueError("Recording requires a test run")
        plan = Manifest.load(manifest)
        plan.check_context()
        if not 1 <= shard <= plan.shards:
            raise ValueError(f"Shard number must be between 1 and {plan.shards}")
        if splits is not None and (splits, opts.group) != (
            plan.shards,
            shard,
        ):
            raise ValueError(
                "pytest-split options disagree with the manifest or shard number"
            )
        subtests = config.pluginmanager.getplugin("subtests")
        subtest_type = getattr(
            pytest, "SubtestReport", getattr(subtests, "SubTestReport", ())
        )
        recorder = Recorder(output, shard, plan.digest(), subtest_type)
        recorder.save(complete=False, exit_code=None)
    except (OSError, ValueError) as error:
        raise pytest.UsageError(f"Shardproof: {error}") from error
    config.pluginmanager.register(recorder, "shardproof-recorder")


def _recorded_id(item: pytest.Item, original: str, current: str) -> str:
    if not current.startswith(original + "@"):
        return current
    names = [
        str(mark.args[0] if mark.args else mark.kwargs.get("name", "default"))
        for mark in item.iter_markers("xdist_group")
    ]
    suffix = current[len(original) + 1 :]
    if names and suffix in (names[0], "_".join(sorted(set(names)))):
        return original
    return current


class Worker:
    original_id = pytest.StashKey[str]()

    def __init__(self, config):
        self.config = config

    def pytest_keyboard_interrupt(self):
        self.config.workeroutput["shardproof_interrupted"] = True

    @pytest.hookimpl(tryfirst=True)
    def pytest_collection_modifyitems(self, items):
        if getattr(self.config.option, "loadgroup", False):
            for item in items:
                if item.get_closest_marker("xdist_group") is not None:
                    item.stash[self.original_id] = item.nodeid

    @pytest.hookimpl(wrapper=True)
    def pytest_runtest_makereport(self, item):
        report = yield
        original = item.stash.get(self.original_id, None)
        if original is not None and original != report.nodeid:
            report.shardproof_original_id = _recorded_id(item, original, report.nodeid)
        return report


class Recorder:
    def __init__(self, path: Path, shard: int, digest: str, subtest_type):
        self.path = path
        self.shard = shard
        self.digest = digest
        self.subtest_type = subtest_type
        self.events = []
        self.failed_subtests: set[str] = set()
        self.interrupted = False

    def save(self, complete: bool, exit_code: int | None):
        write_json(
            self.path,
            {
                "schema": SCHEMA,
                "manifest_sha256": self.digest,
                "shard": self.shard,
                "complete": complete,
                "pytest_exit": exit_code,
                "events": self.events,
            },
        )

    def pytest_runtest_logreport(self, report):
        if isinstance(report, self.subtest_type):
            if report.failed and not hasattr(report, "wasxfail"):
                self.failed_subtests.add(report.nodeid)
            return
        outcome = report.outcome
        if hasattr(report, "wasxfail"):
            outcome = {"skipped": "xfailed", "passed": "xpassed"}.get(outcome, outcome)
        awaiting_call = report.when == "setup" and report.passed
        if not awaiting_call and report.nodeid in self.failed_subtests:
            self.failed_subtests.remove(report.nodeid)
            outcome = "failed"
        nodeid = getattr(report, "shardproof_original_id", report.nodeid)
        self.events.append((nodeid, report.when, outcome))

    def pytest_keyboard_interrupt(self):
        self.interrupted = True

    def pytest_collectreport(self, report):
        if report.failed:
            self.interrupted = True

    @pytest.hookimpl(optionalhook=True)
    def pytest_testnodedown(self, node, error):
        if error is not None or node.workeroutput.get("shardproof_interrupted"):
            self.interrupted = True

    @pytest.hookimpl(trylast=True)
    def pytest_sessionfinish(self, session, exitstatus):
        complete = (
            exitstatus in (pytest.ExitCode.OK, pytest.ExitCode.TESTS_FAILED)
            and not self.interrupted
            and not self.failed_subtests
            and not session.shouldstop
            and not session.shouldfail
        )
        self.save(complete=complete, exit_code=int(exitstatus))
