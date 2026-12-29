<h1><img src="docs/brand/mark.svg" width="36" height="36" align="absmiddle" alt=""> Shardproof</h1>

**Find missing and duplicate tests even when every CI job passes.**

Two jobs can report 50 passes each while covering only 99 of 100 tests. Shardproof compares test IDs to show which test ran twice and which one never ran.

**[Check your GitHub Actions workflow](https://bojieitsit.github.io/shardproof/#check)** · [Try the interactive demo](https://bojieitsit.github.io/shardproof/#demo)

Paste a public GitHub repository URL, a workflow URL or the YAML itself. The free checker looks for [common Playwright and pytest sharding mistakes](docs/workflow-checker.md) in your browser. No installation or test run required.

In [one Playwright workflow](docs/examples.md#playwright-examples), three browsers × three shards meant nine jobs. Each browser got shards `1/9`, `2/9` and `3/9`. We checked with `--list` and found **35 of 82 tests** selected per browser. Changing the denominator to three selected all 82.

## Check a suite

To see which tests actually appeared in each job, run Shardproof locally on your reports. Keep your existing test splitter.

| What you have | What to check | Get started |
| --- | --- | --- |
| **Xcode** · XCTest or Swift Testing | Compare the full test list with each job's `.xcresult` | [Mac demo](#xcode) · [GitHub Action](docs/github-actions-xcode.md) |
| <a name="playwright"></a>**Playwright Test** | Compare each browser's full list with its job lists or results | [Before execution](docs/playwright.md#check-selection-before-running-tests) · [After execution](docs/playwright.md#check-your-suite) |
| **pytest** · separate jobs | Collect the suite once and verify each ID appears exactly once | [Try the demo](#try-the-demo) · [Check your project](docs/pytest.md#check-a-suite) |
| <a name="junit-xml"></a>**JUnit XML** | Find overlap, check an expected total or use a pytest collection to identify omissions | [Check XML files](docs/junit.md) |

Keep the original test jobs required. Failed and skipped tests still count as recorded attempts. If a test disappears from both the expected list and every report, [compare against an earlier run](#compare-two-runs) that recorded it.

Already have XML from two jobs and expect 100 distinct tests? [Check the total](docs/junit.md#check-an-expected-count) in a final step without installing the project's dependencies or running a separate collection.

```bash
shardproof junit --reports first.xml second.xml --shards 2 --expected-count 100
```

Use an independent count for the same suite. Only a full list of expected IDs can tell you which test was omitted.

Running a pytest matrix? [Capture the count during collection](docs/junit.md#group-pytest-reports) and save a small JSON file beside each XML report. Shardproof checks each environment and selection separately. [Two-job example](.github/workflows/junit-pilot.yml)

## Xcode

Replay a [local SnapKit experiment](docs/xcode.md#local-experiment-with-snapkit) on macOS. We deliberately repeated one test in the second job. Both jobs passed, with **31 passes and 30 distinct tests**.

```bash
brew tap bojieitsit/shardproof https://github.com/bojieitsit/shardproof.git
brew install bojieitsit/shardproof/shardproof-xcode
shardproof-xcode --demo
```

<a name="catch-removed-tests-before-a-build"></a>For your project, [check result bundles](docs/xcode.md#check-your-project) or [compare two `.xctestplan` files](docs/xcode.md#compare-test-plans) for removed method selectors before building. The plan comparison works without Xcode.

## Try the demo

In a Python 3.11+ virtual environment, install [pytest-shardproof](https://pypi.org/project/pytest-shardproof/) and run the sample suite.

```bash
python -m pip install pytest-shardproof==0.1.0b13
shardproof demo
```

The demo runs in a temporary directory. Expect `MISMATCH` and **100 passes, 99 unique tests**. The demo exits successfully when it catches the deliberate overlap.

<a name="1-collect-the-plan"></a><a name="2-record-each-shard"></a><a name="3-verify-the-reports"></a>For your pytest jobs, [collect the plan](docs/pytest.md#1-collect-the-plan), [record each shard](docs/pytest.md#2-record-each-shard) and [verify the reports](docs/pytest.md#3-verify-the-reports). <a name="pytest-limits"></a>[See supported configurations](docs/pytest.md#pytest-limits).

## Compare two runs

Even with a single job, Shardproof can flag missing and newly skipped tests in a pull request. [Compare JUnit, Playwright or Xcode reports locally](docs/diff.md) or <a name="compare-a-pull-request"></a>[compare both revisions in GitHub Actions](docs/github-actions-diff.md). Review renames and intentional removals before enabling `--strict`.

## Examples from open source

- <a name="sentry-cocoa"></a>**[Sentry Cocoa](docs/examples.md#sentry-cocoa)** restored 12 method selectors after we compared its Xcode plans and CI logs.
- <a name="desc-example"></a>**[DESC](docs/pytest.md#desc-example)** scheduled only two of three pytest groups for each JAX version. All 24 jobs passed.
- <a name="litellm-example"></a>**[LiteLLM](docs/examples.md#litellm-example)** reduced duplicate IDs across 53 Python jobs from 2,284 to zero.
- <a name="playwright-examples"></a>**[Smart Sentinel Eye](docs/examples.md#playwright-examples)** ran the same 67 Playwright tests in each of four jobs.

<a name="swift-atomics-on-an-iphone-simulator"></a><a name="swift-testing-ui-tests-in-xcode-273"></a><a name="sympy-example"></a>We also reproduced overlaps locally with [Swift Atomics](docs/examples.md#swift-atomics-on-an-iphone-simulator), [Swift Testing UI tests](docs/examples.md#swift-testing-ui-tests-in-xcode-273) and [SymPy](docs/pytest.md#sympy-example).

## GitHub Actions

[Compare runs](docs/github-actions-diff.md) · [Xcode](docs/github-actions-xcode.md) · [Playwright](docs/playwright.md#github-actions) · [pytest](docs/pytest.md#github-actions) · [JUnit XML](docs/junit.md#check-a-ci-run)

You can [try the Xcode action on Linux](docs/github-actions-xcode.md#try-it-without-an-app) with recorded UI test results or find it on [GitHub Marketplace](https://github.com/marketplace/actions/shardproof-for-xcode).

[Beta 13](https://github.com/bojieitsit/shardproof/releases/tag/v0.1.0b13) · [MIT](LICENSE) · [Field checks](docs/field-checks.md) · [Agent skill](docs/agents.md) · [Troubleshooting](docs/troubleshooting.md) · [Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md)

Tried Shardproof on your own tests? [Tell us what worked or where you got stuck](https://github.com/bojieitsit/shardproof/issues/new?template=feedback.yml). Keep your reports private.
