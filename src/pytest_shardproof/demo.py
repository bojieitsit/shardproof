import json
import os
import shutil
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory


def demo(*, full: bool, xdist: bool) -> int:
    if full and not find_spec("pytest_split"):
        raise ValueError("Install pytest-split to run the full demo.")
    if xdist and not find_spec("xdist"):
        raise ValueError("Install pytest-xdist to run with --xdist.")
    with TemporaryDirectory(prefix="shardproof-") as directory:
        run_scenarios(Path(directory), full, xdist)
    return 0


def run_scenarios(workspace: Path, full: bool, xdist: bool) -> None:
    env = {
        key: value for key, value in os.environ.items() if not key.startswith("PYTEST_")
    }
    env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    (workspace / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    shutil.copyfile(
        Path(__file__).with_name("_checkout.py"), workspace / "test_checkout.py"
    )
    workers = ["-p", "xdist", "-n", "2"] if xdist else []

    def run(module: str, *args: str, expected: int = 0) -> str:
        result = subprocess.run(
            [sys.executable, "-m", module, *args],
            cwd=workspace,
            env=env,
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        if result.returncode != expected:
            print(result.stdout, end="", file=sys.stderr)
            raise ValueError(
                f"Demo expected exit code {expected}, got {result.returncode}."
            )
        return result.stdout

    def record(shard: int, output: str, *selection: str) -> None:
        text = run(
            "pytest",
            "-q",
            "--color=no",
            "-p",
            "shardproof",
            *workers,
            "--shardproof-manifest",
            "manifest.json",
            "--shardproof-shard",
            str(shard),
            "--shardproof-output",
            output,
            *selection,
        )
        print(f"  Shard {shard}   {text.strip().splitlines()[-1]}", flush=True)

    def verify(*reports: str, expected: int) -> dict:
        text = run(
            "pytest_shardproof",
            "verify",
            "--manifest",
            "manifest.json",
            "--reports",
            *reports,
            "--strict",
            "--json",
            "result.json",
            expected=expected,
        )
        if full:
            print(text, end="", flush=True)
        return json.loads((workspace / "result.json").read_text(encoding="utf-8"))

    run("pytest_shardproof", "collect", "--output", "manifest.json", "--shards", "2")
    if full:
        print("1. Complete run with pytest-split", flush=True)
        for shard in (1, 2):
            record(
                shard,
                f"shard-{shard}.json",
                "-p",
                "pytest-split",
                "--splits",
                "2",
                "--group",
                str(shard),
            )
        verify("shard-1.json", "shard-2.json", expected=0)
        print("\n2. Overlapping shards with one missing test", flush=True)
    else:
        print("Collected 100 checkout tests for two shards", flush=True)

    tests = [f"test_checkout.py::test_checkout[{i}]" for i in range(1, 101)]
    record(1, "overlap-1.json", *tests[:50])
    record(2, "overlap-2.json", *tests[49:99])
    summary = verify("overlap-1.json", "overlap-2.json", expected=1)
    if (
        summary["missing"] != [tests[99]]
        or summary["duplicates"] != {tests[49]: [1, 2]}
        or summary["outcomes"] != {"passed": 100}
    ):
        raise ValueError("The demo did not reproduce the expected overlap.")
    if full:
        print("\n3. Missing report from shard 2", flush=True)
        verify("shard-1.json", expected=2)
        print("\nAll three scenarios returned the expected exit codes.")
    else:
        print(
            f"\n{summary['status'].upper()}    {summary['outcomes']['passed']} passed, {summary['unique']} unique tests\n"
        )
        print(f"  Missing     {summary['missing'][0]}")
        print(f"  Duplicate   {next(iter(summary['duplicates']))}  (shards 1, 2)")
        print("\nExpected mismatch caught. Strict verification exited with 1.")
