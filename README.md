<h1><img src="docs/brand/mark.svg" width="36" height="36" align="absmiddle" alt=""> Shardproof</h1>

**Catch tests that silently disappear from CI.**

Your pull request adds two tests and drops the refund test. CI stays green and the total goes up. Shardproof can [compare the two runs](#compare-two-runs) even if you have just one job.

If you split tests across jobs, Shardproof also checks each planned test ID against the recorded attempts. Two jobs with 50 passes each can still cover only 99 of the 100 tests.

**[Try the interactive demo](https://bojieitsit.github.io/shardproof/#demo)** to create an overlap, fix the split or see what happens when a report goes missing.

| Test runner or report | Get started |
| --- | --- |
| **Two CI runs** · one or more jobs | [Compare a pull request automatically](docs/github-actions-diff.md) · [Check JUnit, Playwright or Xcode results locally](docs/diff.md) |
| **Xcode** · XCTest and Swift Testing | [Homebrew and demo](#xcode) · [GitHub Action](docs/github-actions-xcode.md) · [Standalone download](https://github.com/bojieitsit/shardproof/releases/download/v0.1.0b11/shardproof-xcode.pyz) |
| **Playwright Test** · native JSON | [Check a split](#playwright) · [Compare runs](docs/diff.md#playwright) · [GitHub Action](docs/playwright.md#github-actions) · [Public CI examples](#playwright-examples) |
| **pytest** · independent CI jobs | [Try the demo](#try-the-demo) with [`pytest-shardproof`](https://pypi.org/project/pytest-shardproof/) · [DESC example](#desc-example) |
| **JUnit XML** · existing reports | [Check for overlap offline](#junit-xml) · [Find missing tests with a pytest collection](docs/junit.md#check-a-pytest-collection) · [LiteLLM example](#litellm-example) |

**[Beta 11](https://github.com/bojieitsit/shardproof/releases/tag/v0.1.0b11)** · [MIT](LICENSE) · [Field checks](docs/field-checks.md) · [Xcode guide](docs/xcode.md) · [SymPy example](#sympy-example) · [Agent skill](docs/agents.md) · [Troubleshooting](docs/troubleshooting.md)

Find [Shardproof for Xcode on GitHub Marketplace](https://github.com/marketplace/actions/shardproof-for-xcode) or [try it on Linux](docs/github-actions-xcode.md#try-it-without-an-app) with recorded UI test results. No Mac or app checkout required for the demo.

## Compare two runs

Download [shardproof-diff.pyz](https://github.com/bojieitsit/shardproof/releases/download/v0.1.0b11/shardproof-diff.pyz) for Python 3.9+ or build it from this checkout to try the sample offline.

```bash
python3 -IS scripts/build_diff.py
python3 -IS dist/shardproof-diff.pyz junit \
  --base examples/diff/base.xml --current examples/diff/current.xml
```

Both reports show three passes. The second report adds two IDs, loses `testRefund` and marks `testTax` as skipped. Check for intentional changes and renames before enabling `--strict`.

With [pytest-shardproof 0.1.0b11](https://pypi.org/project/pytest-shardproof/0.1.0b11/) installed, use `shardproof diff junit --base main.xml --current pr.xml` or `shardproof diff xcode --base Main.xcresult --current PR.xcresult`. [See the examples and limits](docs/diff.md), including exported Xcode JSON and multiple reports per run.

### Compare a pull request

The **GitHub Action** reads two reports already on the runner and adds a counts-only table to the job summary. The example pins the comparison implementation included in beta 10.

```yaml
- uses: bojieitsit/shardproof@ad35f1527e520002d584170ea8b461734dc7c5cf
  with:
    compare: junit
    base-reports: base/tests.xml
    current-reports: current/tests.xml
```

For Playwright Test, set `compare: playwright` and supply JSON reports. For XCTest and Swift Testing, set `compare: xcode` and supply result bundles or exported JSON. [Copy a full pull request workflow](docs/github-actions-diff.md) that runs both revisions and keeps the original test failures visible.

## Playwright

A checkout test passes in Chromium. Did the WebKit job also run it? Save the unsharded list with `npx playwright test --list --reporter=json` and one JSON report per shard. With the Python package installed, check both jobs in any order.

```bash
shardproof playwright --plan list.json --shards 2 --reports first.json second.json --strict
```

In our [two-browser example](docs/playwright.md#replay-the-example), 12 attempts cover 10 distinct tests. Two tests passed on retry. Filtering out one refund test removes two IDs, one per browser. Run `shardproof diff playwright --base base.json --current current.json` to see which ones disappeared.

**Before installing browsers**, [check the CI matrix with `--list`](docs/playwright.md#check-selection-before-running-tests). Compare the full inventory with one JSON list per scheduled job. In the example, scheduling only `1/4` and `2/4` leaves 5 of 10 IDs unselected.

```bash
shardproof playwright --plan list.json --shards 2 --lists list-1.json list-2.json --strict
```

[Generate the reports](docs/playwright.md#check-your-suite) · [Download the standalone checker](https://github.com/bojieitsit/shardproof/releases/download/v0.1.0b11/shardproof-playwright.pyz) · [Use the GitHub Action](docs/playwright.md#github-actions)

### Playwright examples

**Smart Sentinel Eye** had [four green jobs](https://github.com/smartsolutionslab/smart-sentinel-eye/actions/runs/35758153549/attempts/2) that each ran all 67 tests. The team [removed an extra `--` before `--shard`](https://github.com/smartsolutionslab/smart-sentinel-eye/pull/2535). We compared the CI logs and counted **268 executions before the fix and [79 after](https://github.com/smartsolutionslab/smart-sentinel-eye/actions/runs/35779659160/attempts/1)**. All 61 primary tests ran once each after the fix. Only the six [setup and cleanup tests](https://github.com/smartsolutionslab/smart-sentinel-eye/blob/eb10a2d8d502b35c700cc242dae4856aa49775e8/playwright.config.ts#L34-L95) repeated as intended.

We compared public JSON reports locally with `shardproof diff playwright`.

- **[Yep Anywhere](docs/field-checks.md#yep-anywhere)** had two green runs with **671 distinct IDs** each. Between the [first run](https://github.com/kzahel/yepanywhere/actions/runs/50309035609) and the [second](https://github.com/kzahel/yepanywhere/actions/runs/50344687078), two IDs disappeared and two new ones appeared. The team [rewrote the desktop and mobile tests](https://github.com/kzahel/yepanywhere/commit/ad098d494c28396010588730a12e4ee94daa2e32) for a new read-only view.
- **[AudioRouter](docs/field-checks.md#audiorouter)** reported **1,074 distinct IDs** across four shards in both the [December 20](https://github.com/MrDesjardins/audiorouter/actions/runs/50609283288) and [December 21](https://github.com/MrDesjardins/audiorouter/actions/runs/50788110694) runs. All IDs matched, with the same 21 skips. A diff cannot detect tests missing from both runs.

## Xcode

We ran [SnapKit 5.7.1](https://github.com/SnapKit/SnapKit/releases/tag/5.7.1) on an iPhone simulator in two jobs. In the second job we deliberately replaced one test with a similarly named test from the first. Both jobs succeeded. **31 passing results covered 30 distinct tests.**

![Local SnapKit experiment. The second job repeated testHorizontalVerticalDirectionalEdges() and missed testHorizontalVerticalEdges().](docs/snapkit.gif)

Install the standalone checker on macOS and replay the recorded example offline.

```bash
brew tap bojieitsit/shardproof https://github.com/bojieitsit/shardproof.git
brew install bojieitsit/shardproof/shardproof-xcode
shardproof-xcode --demo
```

For your own suite, [enumerate the full plan](docs/xcode.md#check-your-project) once with `xcodebuild`. Keep your existing splitter and compare the results after all jobs finish.

```bash
shardproof-xcode --plan plan.json --shards 2 \
  --results first.xcresult second.xcresult --strict
```

The [GitHub Action](docs/github-actions-xcode.md) accepts result bundles on macOS or exported JSON on Linux. No changes to your app or test targets are required. Shardproof counts each parameterized Swift test once per function. [Tested on Xcode 16.4, 26.6, 27.2 and 27.3](docs/xcode.md#what-shardproof-checks).

### Catch removed tests before a build

A new test plan can leave a test out of both the expected list and the results. Shardproof compares the explicit method selectors in two `.xctestplan` files on Linux, macOS or Windows. No Xcode installation is needed for this check.

```bash
shardproof-xcode --compare-plans base.xctestplan current.xctestplan --strict
```

[Datadog's RUM plan](docs/field-checks.md#datadog) grew from 27 to 34 selectors while a one-letter typo dropped an existing test. Replaying the change flags one removal and eight additions. Review removals for renames or intentional changes. [Try the example](docs/xcode.md#compare-test-plans) or [check a pull request](docs/github-actions-xcode.md#compare-test-plans).

### Sentry Cocoa

Both TestServer jobs passed after the move from V9 to V10, but **12 network tracker tests were missing from the V10 plan**. We found the gap by manually comparing Sentry's Xcode test plans and public CI logs. The V9 runs showed which tests had passed on each platform.

After [our report](https://github.com/getsentry/sentry-cocoa/issues/10141), the Sentry team [restored all 12 selectors](https://github.com/getsentry/sentry-cocoa/pull/10147). Ten tests returned on both platforms. Mac Catalyst also regained two Session Replay tests.

| Platform | Passed before the fix | Passed with the fix |
| --- | ---: | ---: |
| macOS | [5](https://github.com/getsentry/sentry-cocoa/actions/runs/49550135438/job/152566243480) | [15](https://github.com/getsentry/sentry-cocoa/actions/runs/49795955395/job/153419235501) |
| Mac Catalyst | [5](https://github.com/getsentry/sentry-cocoa/actions/runs/49550135438/job/152566243501) | [17](https://github.com/getsentry/sentry-cocoa/actions/runs/49795955395/job/153419235440) |

[Replay the original plans and the fix](docs/field-checks.md#sentry-cocoa) with `--compare-plans`. Keep a separate expected list for each platform to check actual results.

### Swift Atomics on an iPhone simulator

We split [Swift Atomics 1.3.1](https://github.com/apple/swift-atomics/tree/0442cb5a3f98ab802acb777929fdb446bda11a34) into two local jobs. One passed 987 tests and the other passed 985. Shardproof confirmed all 1,972 ran exactly once.

We deliberately changed the selector for `test_bitwiseAndThenLoad_acquiring()` in the second job from `BasicAtomicInt32Tests` to `BasicAtomicInt16Tests`. Xcode still reported **1,972 passes**. Shardproof found **1,971 distinct tests** and flagged the missing Int32 test and the duplicate Int16 test.

### Swift Testing UI tests in Xcode 27.3

**Two jobs passed. Neither tapped Add item.** In our [SwiftUI cart example](examples/ios-ui/README.md), we deliberately ran the empty-cart check in both jobs. Shardproof flagged `startsEmpty()` as a duplicate and `tapAddsItem()` as missing.

Replay the actual simulator exports from the repository root with Python 3.9+ alone.

```bash
python3 -IS scripts/check_xcode.py --ui --replay
```

Expect `PASSED` for the control and `MISMATCH` for the overlap. The replay exits successfully when both verdicts and the exact IDs match.

## JUnit XML

Already have one JUnit XML file per job? Download [shardproof-junit.pyz](https://github.com/bojieitsit/shardproof/releases/download/v0.1.0b11/shardproof-junit.pyz) and compare the reports with Python 3.9+. No plugin or test rerun required. Use one run attempt and one environment at a time.

```bash
python3 -IS shardproof-junit.pyz --reports 'reports/*.xml' --shards 2
```

Set `--shards` to your planned job count. The checker compares exact `(classname, name)` pairs, including parameter values. Add `--strict` to exit with code 1 on overlap. XML alone cannot reveal tests missing from every report.

To find missing tests, collect the full pytest suite once and compare it with the XML reports in a final CI step. The test jobs can keep their existing reporter. No Shardproof plugin is required.

```bash
python -m pytest --collect-only -q --color=no --disable-warnings > collected.txt
python3 -IS shardproof-junit.pyz --pytest-collection collected.txt \
  --shards 2 --reports first.xml second.xml --strict
```

Use the same revision, pytest root and environment for the collection and both jobs. Keep your existing `--junitxml` commands and job exit codes. [Try the sample](docs/junit.md#check-a-pytest-collection) or [reproduce the SymPy result without xdist](docs/sympy.md#check-the-xml-without-a-recording-plugin).

### LiteLLM example

We ran Shardproof locally on 53 public JUnit reports from [a successful LiteLLM run](https://github.com/BerriAI/litellm/actions/runs/49578958921). The Python 3.12 jobs recorded 176,699 test cases and 174,415 distinct IDs. We [reported 2,284 IDs that each appeared in two jobs](https://github.com/BerriAI/litellm/issues/58805).

One file accounted for 1,620 of them. The workflow listed `test_mcp_server_manager.py` in both [mcp-elicitation](https://github.com/BerriAI/litellm/blob/fddc281d141f37b1eff1466741e609cbb378273f/.github/workflows/test-unit.yml#L707-L716) and [mcp-oauth](https://github.com/BerriAI/litellm/blob/fddc281d141f37b1eff1466741e609cbb378273f/.github/workflows/test-unit.yml#L974-L984). We found the same overlap in the eight affected jobs from [a second run](https://github.com/BerriAI/litellm/actions/runs/49503790950).

LiteLLM [merged a fix](https://github.com/BerriAI/litellm/pull/58820) that assigned each of the ten affected files to one shard and added a CI check for overlapping file selections. The team compared all 53 Python 3.12 shards in two runs. **The number of test IDs recorded in multiple shards fell from 2,284 in the [baseline run](https://github.com/BerriAI/litellm/actions/runs/49601863906) to zero in the [PR run](https://github.com/BerriAI/litellm/actions/runs/49608301022).**

We independently checked all 106 reports. [Every one of the 2,284 previously duplicated IDs still appears exactly once in the PR reports](docs/field-checks.md#litellm).

## Try the demo

![Shardproof finds 99 unique tests in 100 passes. Checkout case 100 is missing and case 50 ran in both shards.](docs/demo.gif)

The pytest integration supports Python 3.11+ and pytest 8.2–9.x. Create a virtual environment and install the beta from PyPI.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install pytest-shardproof==0.1.0b11
shardproof demo
```

On Windows PowerShell, create the environment with `py -m venv .venv` and activate it with `.\.venv\Scripts\Activate.ps1`.

The demo runs a small checkout suite in a temporary directory. It deliberately overlaps two groups and checks the exact missing and duplicate IDs. You should see `MISMATCH`. The inner verification returns 1 and the demo returns 0 when it reproduces the problem.

To also try a clean split and a missing report with two local workers per job, install the `parallel` extra.

```bash
python -m pip install "pytest-shardproof[parallel]==0.1.0b11"
shardproof demo --all --xdist
```

## DESC example

All [24 JAX compatibility jobs](https://github.com/PlasmaControl/DESC/actions/runs/38797937874) passed, but **one entire group never ran**. DESC split its unit tests into [three pytest groups](https://github.com/PlasmaControl/DESC/blob/1d5c1d55f14cc594043ba1b9ee69c44538058ef7/.github/workflows/jax_tests.yml#L64-L69). The matrix scheduled [only groups 1 and 2](https://github.com/PlasmaControl/DESC/blob/1d5c1d55f14cc594043ba1b9ee69c44538058ef7/.github/workflows/jax_tests.yml#L19-L38) for each of 12 JAX versions.

We compared public CI logs from the same checkout. Each JAX version recorded the same 582 test IDs. The [regular unit jobs](https://github.com/PlasmaControl/DESC/actions/runs/38797937468) recorded 873 distinct IDs across Python versions, including **291 absent from every JAX job**. DESC [merged our one-line fix](https://github.com/PlasmaControl/DESC/pull/2451) to schedule group 3 for each version, expanding the matrix from 24 to 36 jobs.

For a three-way split, set `--shards 3` when you [collect the plan](#1-collect-the-plan) for each version. If only two reports arrive, [verification](#3-verify-the-reports) returns `INCOMPLETE` (exit 2) and leaves the missing test count unknown.

## SymPy example

We ran two unchanged test files from SymPy 1.14.0 in two local pytest jobs. Then we reversed the file order in the second job. Both jobs still exited successfully, with the same totals across the two jobs.

| File order | Passed | Skipped | Xfailed | Unique test IDs |
| --- | ---: | ---: | ---: | ---: |
| Same in both jobs | 153 | 1 | 1 | 155 |
| Reversed in job 2 | 153 | 1 | 1 | **154** |

Two different tests share the name `test_issue_3449`. Shardproof showed which one ran twice and which one never ran.

```text
Missing:
  'sympy/core/tests/test_numbers.py::test_issue_3449'

Duplicate:
  'sympy/core/tests/test_power.py::test_issue_3449' (shards: 1, 2)
```

[Reproduce the experiment](docs/sympy.md) with pytest-split 0.11.0 and `least_duration`. We introduced the order change locally and confirmed the result with JUnit XML.

## Check a suite

Use this distribution check when **separate pytest invocations** should cover one suite exactly once. Keep your existing splitter. For one job such as `pytest -n auto`, [compare JUnit reports between runs](#compare-two-runs).

Run the following commands from your project's root in the environment that runs your tests. The example uses pytest-split, included in the `parallel` extra.

```bash
python -m pip install "pytest-shardproof[parallel]==0.1.0b11"
```

To install from source, run `python -m pip install ".[parallel]"` from the Shardproof repository root, then return to your project. The plugin stays idle until you pass recording options.

### 1. Collect the plan

```bash
shardproof collect --shards 2 --output .shardproof/plan.json
```

Collect once per run in the same checkout and environment as the test jobs. Pass shared selectors after `--`, for example `-- tests/unit -m "not slow"`. Apply those selectors to each job. Leave shard-specific selection out of the plan.

If you usually run `python -m pytest`, use `python -m pytest_shardproof collect` so both commands can import modules from your working directory.

### 2. Record each shard

Give each job a copy of the **same plan** and its own output path. Try both commands locally with a suite of at least two tests.

```bash
pytest --splits 2 --group 1 \
  --shardproof-manifest .shardproof/plan.json \
  --shardproof-output .shardproof/shard-1.json

pytest --splits 2 --group 2 \
  --shardproof-manifest .shardproof/plan.json \
  --shardproof-output .shardproof/shard-2.json
```

Shardproof reads the one-based shard number from pytest-split. For manual splits, replace `--splits 2 --group 1` with `--shardproof-shard 1` and your own selection. If your jobs already use local pytest-xdist workers, keep your usual `-n` setting. The controller records setup, call and teardown events.

### 3. Verify the reports

```bash
shardproof verify \
  --manifest .shardproof/plan.json \
  --reports '.shardproof/shard-*.json' \
  --json .shardproof/result.json \
  --markdown .shardproof/summary.md \
  --strict
```

| Distribution | Default exit | Strict exit | Meaning |
| --- | ---: | ---: | --- |
| PASSED | 0 | 0 | Every planned ID has one accounted-for attempt. |
| MISMATCH | 0 | 1 | Complete evidence shows missing, unexpected or repeated IDs. |
| INCOMPLETE | 2 | 2 | A job is absent, interrupted or incompatible, or a report is invalid. |

Invalid arguments and unreadable manifests also return 2. A missing shard makes the number of missing tests unknown. Two reports for the same shard are an input error.

**Keep every original pytest job as a required check.** Distribution and pytest outcomes are independent. A recorded failure, skip, expected failure or setup error counts as an attempt. A setup error or skip can prevent a test body from running. Teardown errors are reported in addition to the primary outcome.

## GitHub Actions

For XCTest and Swift Testing, use the [Xcode action](docs/github-actions-xcode.md).

The [manual workflow](.github/workflows/shards.yml) checks this repository's tests across two independent jobs. It shares a plan through artifacts, uploads reports even after test failures and posts a counts-only job summary. Use **Re-run all jobs** to generate a fresh plan for each attempt.

When adapting the workflow, install your project's test dependencies and `"pytest-shardproof[parallel]==0.1.0b11"` in the plan and test jobs. The verify job only needs `pytest-shardproof==0.1.0b11`.

Start in warning mode by omitting `--strict`. Keep reports in a fresh directory per run. Use `--summary-only` to hide test IDs in verification logs. Restrict access to manifests, reports and detailed JSON. Node IDs may include sensitive parameter values. Markdown output contains no test IDs.

## Pytest limits

- Each plan covers one Python version, platform, pytest version, revision and CI attempt. Run verification separately for each environment in a matrix.
- A random run ID and a SHA-256 digest tie Shardproof JSON reports to a particular collection. Git HEAD is checked when available, with GITHUB_SHA as a fallback. JUnit XML lacks this binding. Dirty working trees, dependency changes and forged artifacts are outside this check.
- Collection imports project code and executes hooks. Use a trusted checkout. Collection adds work to CI and requires stable, unique IDs. Tests excluded from the plan and all jobs are invisible.
- Subtests count toward their parent test's outcome on pytest 9 and on pytest 8 with the optional `pytest-subtests` plugin. Shardproof checks the distribution of collected IDs, so it cannot detect missing iterations inside a test.
- Use one nonempty report per shard. Intentional overlap, automatic retries, distributed workers on different hosts and partial reruns are outside the supported scope. Repeated attempts within a shard are reported separately.

Tried Shardproof? [Tell us what worked or where you got stuck](https://github.com/bojieitsit/shardproof/issues/new?template=feedback.yml). A sentence about your setup is enough. Keep your reports private.

[Contribution guide](CONTRIBUTING.md) · [Troubleshooting](docs/troubleshooting.md) · [Changelog](CHANGELOG.md)
