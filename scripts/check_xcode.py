import argparse
import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
PYTHON = [sys.executable, "-IS"]


@dataclass(frozen=True)
class Job:
    name: str
    selectors: tuple[str, ...]


@dataclass(frozen=True)
class Sample:
    source: Path
    scheme: str
    first: Job
    second: Job
    overlap: Job
    missing: str
    duplicate: str


CHECKOUT = Sample(
    source=ROOT / "examples" / "ios",
    scheme="Checkout",
    first=Job("cart", ("CheckoutTests/CartTests",)),
    second=Job("shipping", ("CheckoutTests/ShippingTests",)),
    overlap=Job(
        "drift",
        (
            "CheckoutTests/CartTests/testTwoItems()",
            "CheckoutTests/ShippingTests/paidShipping(cents:)",
        ),
    ),
    missing="CheckoutTests/ShippingTests/threshold()",
    duplicate="CheckoutTests/CartTests/testTwoItems()",
)
UI = Sample(
    source=ROOT / "examples" / "ios-ui",
    scheme="Cart",
    first=Job("empty", ("CartUITests/EmptyCart",)),
    second=Job("add", ("CartUITests/AddItem",)),
    overlap=Job("repeat", ("CartUITests/EmptyCart",)),
    missing="CartUITests/AddItem/tapAddsItem()",
    duplicate="CartUITests/EmptyCart/startsEmpty()",
)


def simulator(work: Path, project: list[str]) -> str:
    if os.environ.get("SIMULATOR_UDID"):
        return os.environ["SIMULATOR_UDID"]
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise SystemExit("Set SIMULATOR_UDID to an available iPhone simulator.")
    devices = json.loads(
        subprocess.check_output(
            ["xcrun", "simctl", "list", "devices", "available", "-j"]
        )
    )
    destinations = subprocess.check_output(
        [*project, "-sdk", "iphonesimulator", "-showdestinations"],
        cwd=work,
        text=True,
        stderr=subprocess.STDOUT,
    ).split("Ineligible destinations")[0]
    for runtime in devices["devices"].values():
        for device in runtime:
            if (
                "iPhone" in device["deviceTypeIdentifier"]
                and device["udid"] in destinations
            ):
                return device["udid"]
    raise SystemExit("No eligible iPhone simulator for the selected scheme.")


def planned_ids(path: Path) -> list[str]:
    plan = json.loads(path.read_text())
    return sorted(item["identifier"] for item in plan["values"][0]["enabledTests"])


def verify(
    work: Path, sample: Sample, plan: str, extension: str, *, overlap: bool
) -> None:
    first = sample.first.name
    second = sample.overlap.name if overlap else sample.second.name
    count = len(planned_ids(sample.source / "exports/plan.json"))
    summary = f"{plan}-{second}-{extension}.json"
    command = [
        *PYTHON,
        "dist/shardproof-xcode.pyz",
        "--plan",
        plan,
        "--shards",
        "2",
        "--results",
        f"{first}.{extension}",
        f"{second}.{extension}",
        "--strict",
        "--json",
        summary,
    ]
    case = "Deliberate overlap" if overlap else "Control"
    print(f"{case}: {first} + {second} ({plan}, {extension})", flush=True)
    code = subprocess.run(command, cwd=work, check=False).returncode
    if code != int(overlap):
        raise SystemExit(f"Unexpected checker exit code {code}")
    result = json.loads((work / summary).read_text())
    expected = {
        "status": "mismatch" if overlap else "passed",
        "expected": count,
        "recorded": count,
        "unique": count - 1 if overlap else count,
        "outcomes": {"passed": count},
        "missing": [sample.missing] if overlap else [],
        "duplicates": {sample.duplicate: [1, 2]} if overlap else {},
        "unexpected": [],
        "repeats": {},
        "errors": [],
    }
    for key, value in expected.items():
        if result[key] != value:
            raise SystemExit(f"Unexpected {key} for {first} + {second} ({extension})")


def verify_diff(work: Path, extension: str) -> None:
    output = f"diff-{extension}.json"
    check = subprocess.run(
        [
            *PYTHON,
            "dist/shardproof-diff.pyz",
            "xcode",
            "--base",
            f"shipping.{extension}",
            "--current",
            f"drift.{extension}",
            "--strict",
            "--json",
            output,
        ],
        cwd=work,
        check=False,
    )
    if check.returncode != 1:
        raise SystemExit(f"Expected a mismatch for the {extension} comparison")
    result = json.loads((work / output).read_text(encoding="utf-8"))
    if (
        result["missing"] != [CHECKOUT.missing]
        or result["added"] != [CHECKOUT.duplicate]
        or result["newly_skipped"] != []
    ):
        raise SystemExit(f"Unexpected changes in the {extension} comparison")


def run_simulator(work: Path, sample: Sample) -> None:
    subprocess.run(["xcodebuild", "-version"], check=True)
    subprocess.run(["xcrun", "xcresulttool", "version"], check=True)
    shutil.copytree(sample.source / "Tests", work / "Tests")
    if (sample.source / "App").is_dir():
        shutil.copytree(sample.source / "App", work / "App")
    shutil.copy(sample.source / "project.yml", work)
    subprocess.run(
        ["xcodegen", "generate"], cwd=work, check=True, stdout=subprocess.DEVNULL
    )
    project = [
        "xcodebuild",
        "-project",
        f"{sample.scheme}.xcodeproj",
        "-scheme",
        sample.scheme,
    ]
    device = simulator(work, project)

    def build(*args: str) -> None:
        command = [
            *project,
            "-destination",
            f"id={device}",
            "-derivedDataPath",
            work / "DerivedData",
            "-parallel-testing-enabled",
            "NO",
            *args,
        ]
        result = subprocess.run(
            command, cwd=work, capture_output=True, text=True, check=False
        )
        if result.returncode:
            diagnostics = [
                line
                for line in (result.stdout + result.stderr).splitlines()
                if "error:" in line.lower() or "failed" in line.lower()
            ]
            for line in diagnostics[-10:]:
                print(
                    line.replace(str(work), "<work>").replace(device, "<simulator>"),
                    file=sys.stderr,
                )
            raise SystemExit(
                f"xcodebuild {args[0]} failed with exit code {result.returncode}"
            )

    print(f"Building the {sample.scheme} tests", flush=True)
    build("build-for-testing")
    print(f"Enumerating the {sample.scheme} tests", flush=True)
    for style, filename in (("flat", "plan.json"), ("hierarchical", "hierarchy.json")):
        build(
            "test-without-building",
            "-enumerate-tests",
            "-test-enumeration-style",
            style,
            "-test-enumeration-format",
            "json",
            "-test-enumeration-output-path",
            filename,
        )
    actual = planned_ids(work / "plan.json")
    expected = planned_ids(sample.source / "exports/plan.json")
    if actual != expected:
        raise SystemExit(
            f"Unexpected {sample.scheme} IDs: {actual!r}. Expected {expected!r}."
        )
    for job in (sample.first, sample.second, sample.overlap):
        print(f"Running {job.name}", flush=True)
        bundle = f"{job.name}.xcresult"
        build(
            "test-without-building",
            *(f"-only-testing:{s}" for s in job.selectors),
            "-resultBundlePath",
            bundle,
        )
        with (work / f"{job.name}.json").open("wb") as stream:
            subprocess.run(
                [
                    "xcrun",
                    "xcresulttool",
                    "get",
                    "test-results",
                    "tests",
                    "--path",
                    bundle,
                ],
                cwd=work,
                stdout=stream,
                check=True,
            )


def check(work: Path, sample: Sample, replay: bool) -> None:
    subprocess.run([*PYTHON, ROOT / "scripts/build_xcode.py"], cwd=work, check=True)
    if replay:
        shutil.copytree(sample.source / "exports", work, dirs_exist_ok=True)
    else:
        run_simulator(work, sample)
    formats = ("json",) if replay else ("xcresult", "json")
    for plan in ("plan.json", "hierarchy.json"):
        for extension in formats:
            verify(work, sample, plan, extension, overlap=False)
            verify(work, sample, plan, extension, overlap=True)
    if sample == CHECKOUT:
        subprocess.run([*PYTHON, ROOT / "scripts/build_diff.py"], cwd=work, check=True)
        for extension in formats:
            verify_diff(work, extension)
    print("Check passed. Shardproof caught the expected missing and duplicate IDs.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Check Xcode test distribution on an iPhone simulator."
    )
    parser.add_argument(
        "--ui",
        action="store_true",
        help="Run the Swift Testing UI sample (Xcode 27.3).",
    )
    parser.add_argument(
        "--replay",
        action="store_true",
        help="Use recorded JSON without Xcode or a simulator.",
    )
    args = parser.parse_args()
    with TemporaryDirectory(prefix="shardproof-ios-") as directory:
        check(Path(directory).resolve(), UI if args.ui else CHECKOUT, args.replay)
