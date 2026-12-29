import os
from pathlib import Path

import pytest

from .artifacts import context, validate_output, write_json
from .junit_groups import (
    PLAN_FORMAT,
    SIDECAR_FORMAT,
    metadata,
    sidecar_path,
    xml_digest,
)


def prepare_output(path: Path, expected_format: str) -> None:
    validate_output(path)
    if path.exists():
        try:
            metadata(path, expected_format)
        except ValueError as error:
            raise ValueError(
                f"{path}: refusing to overwrite an unrelated file"
            ) from error
        path.unlink()


class JUnitCapture:
    def __init__(self, config: pytest.Config):
        opts = config.option
        if opts.shardproof_manifest is not None or opts.shardproof_output is not None:
            raise ValueError("Use JUnit capture separately from Shardproof recording")
        self.interrupted = False
        self.shards = getattr(opts, "splits", None)
        self.shard = opts.shardproof_shard
        group = getattr(opts, "group", None)
        plan = opts.shardproof_count_plan
        xmlpath = getattr(opts, "xmlpath", None)
        xml = (
            Path(os.path.abspath(os.path.expanduser(os.path.expandvars(xmlpath))))
            if xmlpath
            else None
        )
        self.xml = None
        if plan is not None:
            if opts.shardproof_sidecar or not opts.collectonly:
                raise ValueError(
                    "Use --shardproof-count-plan with --collect-only and no --shardproof-sidecar"
                )
            if self.shards is not None or group is not None or self.shard is not None:
                raise ValueError(
                    "Collect the count plan without --splits, --group or --shardproof-shard"
                )
            self.output = config.invocation_params.dir / plan
            self.schema = PLAN_FORMAT
        else:
            if xml is None or opts.collectonly:
                raise ValueError(
                    "--shardproof-sidecar requires a test run with --junitxml"
                )
            self.xml = xml
            self.output = sidecar_path(xml)
            self.schema = SIDECAR_FORMAT
            if self.shards is not None:
                if self.shard is not None and self.shard != group:
                    raise ValueError("--shardproof-shard disagrees with --group")
                self.shard = group
            if self.shard is None or not 1 <= self.shard <= 10000:
                raise ValueError(
                    "Provide --shardproof-shard or use pytest-split with --group"
                )
            if (
                self.shards is not None
                and not max(2, self.shard) <= self.shards <= 10000
            ):
                raise ValueError(
                    "Expected 2 to 10000 shards including the selected group"
                )
        if xml is not None:
            validate_output(xml)
            if xml.resolve() == self.output.resolve() or (
                xml.exists() and self.output.exists() and xml.samefile(self.output)
            ):
                raise ValueError(
                    "JUnit XML and Shardproof metadata need separate files"
                )
        prepare_output(self.output, self.schema)
        self.context = dict(context(), markers=opts.markexpr, keywords=opts.keyword)
        if not self.context["revision"].strip():
            raise ValueError("JUnit capture requires a Git checkout or GITHUB_SHA")

    def pytest_keyboard_interrupt(self):
        self.interrupted = True

    def pytest_collectreport(self, report):
        if report.failed:
            self.interrupted = True

    @pytest.hookimpl(optionalhook=True)
    def pytest_testnodedown(self, error):
        if error is not None:
            self.interrupted = True

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_sessionfinish(self, session, exitstatus):
        result = yield
        if (
            exitstatus not in (pytest.ExitCode.OK, pytest.ExitCode.TESTS_FAILED)
            or self.interrupted
            or session.shouldstop
            or session.shouldfail
        ):
            return result
        data = {"format": self.schema, "context": self.context}
        try:
            if self.xml is None:
                if exitstatus != pytest.ExitCode.OK or not session.items:
                    return result
                if len({item.nodeid for item in session.items}) != len(session.items):
                    raise ValueError("Collection contains duplicate test IDs")
                data["expected"] = len(session.items)
            else:
                data.update(
                    shard=self.shard,
                    shards=self.shards,
                    xml_sha256=xml_digest(self.xml),
                )
            if self.output.exists() or self.output.is_symlink():
                raise ValueError("Capture output was created during the test run")
            write_json(self.output, data)
        except (OSError, ValueError) as error:
            pytest.exit(
                f"Shardproof: {error}",
                returncode=exitstatus or pytest.ExitCode.USAGE_ERROR,
            )
        return result
