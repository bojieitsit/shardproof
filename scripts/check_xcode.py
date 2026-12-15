import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples" / "ios"
PYTHON = [sys.executable, "-IS"]
PROJECT = ["xcodebuild", "-project", "Checkout.xcodeproj", "-scheme", "Checkout"]
MISSING = "CheckoutTests/ShippingTests/threshold()"
DUPLICATE = "CheckoutTests/CartTests/testTwoItems()"


def simulator(work: Path) -> str:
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
        [*PROJECT, "-sdk", "iphonesimulator", "-showdestinations"],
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
    raise SystemExit("No eligible iPhone simulator for the Checkout scheme.")


def planned_ids(path: Path) -> list[str]:
    plan = json.loads(path.read_text())
    return sorted(item["identifier"] for item in plan["values"][0]["enabledTests"])


def verify(work: Path, second: str, extension: str) -> None:
    overlap = second == "drift"
    summary = f"{second}-{extension}.json"
    command = [
        *PYTHON,
        "dist/shardproof-xcode.pyz",
        "--plan",
        "plan.json",
        "--shards",
        "2",
        "--results",
        f"cart.{extension}",
        f"{second}.{extension}",
        "--strict",
        "--summary-only",
        "--json",
        summary,
    ]
    print(f"Checking cart + {second} ({extension})", flush=True)
    code = subprocess.run(command, cwd=work, check=False).returncode
    if code != int(overlap):
        raise SystemExit(f"Unexpected checker exit code {code}")
    result = json.loads((work / summary).read_text())
    expected = {
        "status": "mismatch" if overlap else "passed",
        "expected": 4,
        "recorded": 4,
        "unique": 3 if overlap else 4,
        "outcomes": {"passed": 4},
        "missing": [MISSING] if overlap else [],
        "duplicates": {DUPLICATE: [1, 2]} if overlap else {},
        "unexpected": [],
        "repeats": {},
        "errors": [],
    }
    for key, value in expected.items():
        if result[key] != value:
            raise SystemExit(f"Unexpected {key} for cart + {second} ({extension})")


def check(work: Path) -> None:
    subprocess.run(["xcodebuild", "-version"], check=True)
    subprocess.run(["xcrun", "xcresulttool", "version"], check=True)
    subprocess.run([*PYTHON, ROOT / "scripts/build_xcode.py"], cwd=work, check=True)
    shutil.copytree(SAMPLE / "Tests", work / "Tests")
    shutil.copy(SAMPLE / "project.yml", work)
    subprocess.run(
        ["xcodegen", "generate"], cwd=work, check=True, stdout=subprocess.DEVNULL
    )
    device = simulator(work)

    def build(*args: str) -> None:
        command = [
            *PROJECT,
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

    print("Building the Checkout tests", flush=True)
    build("build-for-testing")
    print("Enumerating the Checkout tests", flush=True)
    build(
        "test-without-building",
        "-enumerate-tests",
        "-test-enumeration-style",
        "flat",
        "-test-enumeration-format",
        "json",
        "-test-enumeration-output-path",
        "plan.json",
    )
    actual = planned_ids(work / "plan.json")
    expected = planned_ids(SAMPLE / "exports/plan.json")
    if actual != expected:
        raise SystemExit(f"Unexpected Checkout IDs: {actual!r}. Expected {expected!r}.")
    jobs = {
        "cart": ["CheckoutTests/CartTests"],
        "shipping": ["CheckoutTests/ShippingTests"],
        "drift": [DUPLICATE, "CheckoutTests/ShippingTests/paidShipping(cents:)"],
    }
    for name, selectors in jobs.items():
        print(f"Running {name}", flush=True)
        bundle = f"{name}.xcresult"
        build(
            "test-without-building",
            *(f"-only-testing:{s}" for s in selectors),
            "-resultBundlePath",
            bundle,
        )
        with (work / f"{name}.json").open("wb") as stream:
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
    for extension in ("xcresult", "json"):
        verify(work, "shipping", extension)
        verify(work, "drift", extension)


if __name__ == "__main__":
    with TemporaryDirectory(prefix="shardproof-ios-") as directory:
        check(Path(directory).resolve())
