# Shardproof for pytest

`pytest-shardproof` provides the Shardproof command and pytest plugin. Compare two CI runs for missing and newly skipped tests, even with a single job. For suites split across jobs, check that each planned ID appears exactly once.

For XCTest and Swift Testing, `shardproof xcode --demo` replays a local SnapKit experiment. The [Xcode guide](https://github.com/bojieitsit/shardproof/blob/main/docs/xcode.md) also covers standalone installation on macOS and a GitHub Action.

To [review a test plan change](https://github.com/bojieitsit/shardproof/blob/v0.1.0b6/docs/xcode.md#compare-test-plans) before building an app, run `shardproof xcode --compare-plans base.xctestplan current.xctestplan --strict`. This checks for removed method selectors in explicit selections. No Xcode installation is required.

## Try it

Use a virtual environment with Python 3.11 or later.

```bash
python -m pip install pytest-shardproof==0.1.0b13
shardproof demo
```

The demo runs real tests in a temporary directory. It deliberately overlaps two groups and shows which test ran twice and which one never ran. The demo exits successfully when it catches the expected mistake.

In a [local experiment with two SymPy test files](https://github.com/bojieitsit/shardproof#sympy-example), reversing the file order in one job left both jobs green. Shardproof found 154 unique test IDs in 155 results.

## Compare two runs

Keep a report from a full run on the base revision. Run the same suite on the current revision with the same environment, reporter and filters. Choose the command for your reports.

```bash
shardproof diff junit --base main.xml --current pr.xml
shardproof diff playwright --base main.json --current pr.json
shardproof diff xcode --base main.xcresult --current pr.xcresult
```

Review disappearances for renames and planned removals. The [comparison guide](https://github.com/bojieitsit/shardproof/blob/main/docs/diff.md) covers multiple reports, exported Xcode JSON and strict mode. The comparison works on existing files without a plugin in the test jobs.

## Compare a pull request

[Run the GitHub Action](https://github.com/bojieitsit/shardproof/blob/v0.1.0b13/docs/github-actions-diff.md) to compare a pull request with the base commit. It writes counts to the job summary and hides test IDs in the log by default.

## Verify Playwright shards

Before installing browsers, save the full inventory with `npx playwright test --list --reporter=json`. Repeat the command with each scheduled job's actual `--shard` value to produce `list-1.json` and `list-2.json`. Check [which tests the jobs select](https://github.com/bojieitsit/shardproof/blob/v0.1.0b13/docs/playwright.md#check-selection-before-running-tests).

```bash
shardproof playwright --plan list.json --shards 2 --lists list-1.json list-2.json --strict
```

If every job lists the full suite, [check for an extra argument separator](https://github.com/bojieitsit/shardproof/blob/v0.1.0b13/docs/playwright.md#when-every-job-lists-the-full-suite). Shardproof can flag `--shard` after `--` without printing your command line.

After running the tests, use the same inventory and one execution report per native shard to check what ran.

```bash
shardproof playwright --plan list.json --shards 2 --reports first.json second.json --strict
```

The [Playwright guide](https://github.com/bojieitsit/shardproof/blob/v0.1.0b13/docs/playwright.md) includes a Chromium and WebKit example. Each project has its own IDs. A retry in one job counts as another attempt without creating a duplicate.

## Group JUnit reports by pytest selection

With pytest-split, install `pytest-shardproof[parallel]==0.1.0b13` in your project's test environment. Run the first command once per selection, then run one command per shard. Send the plan, XML files and adjacent `.xml.json` files to a final job.

```bash
python -m pytest tests/ --collect-only -qq --shardproof-count-plan=plan.json
python -m pytest tests/ --splits 2 --group 1 --junitxml=1.xml --shardproof-sidecar
python -m pytest tests/ --splits 2 --group 2 --junitxml=2.xml --shardproof-sidecar
shardproof junit --count-plans plan.json --shards 2 --reports 1.xml 2.xml --summary-only
```

The [matrix guide](https://github.com/bojieitsit/shardproof/blob/v0.1.0b13/docs/junit.md#group-pytest-reports) covers Git checkouts, multiple plans and an advisory GitHub Actions job. Matching includes the commit, Python and pytest versions, platform, run and attempt, and `-m` and `-k` filters. A count cannot tell you which IDs were missing.

## Already have JUnit XML?

Compare one report per job from the same run and environment. The test jobs can keep their existing reporter.

```bash
shardproof junit --reports first.xml second.xml --shards 2 --strict
```

The checker finds `(classname, name)` pairs that occur in multiple reports. JUnit alone cannot tell you which tests were absent from all jobs. See the [LiteLLM example](https://github.com/bojieitsit/shardproof#litellm-example) and [standalone JUnit checker](https://github.com/bojieitsit/shardproof/blob/v0.1.0b13/docs/junit.md).

If you know the expected number of distinct tests for this selection, [check the total](https://github.com/bojieitsit/shardproof/blob/v0.1.0b13/docs/junit.md#check-an-expected-count) without a separate collection job.

```bash
shardproof junit --reports first.xml second.xml --shards 2 --expected-count 155
```

Replace 155 with an independent count for the same suite, filters and environment. The check flags a lower or higher unique count and cross-job duplicates. Equal totals can hide a substituted ID.

To identify missing tests, collect the full suite without any shard selection. Use the same revision, pytest root and environment in the test jobs. Keep the original job exit codes visible.

```bash
python -m pytest --collect-only -q --color=no --disable-warnings > collected.txt
shardproof junit --pytest-collection collected.txt --shards 2 \
  --reports first.xml second.xml --strict
```

The final step can identify missing node IDs from standard pytest XML. If you already have a plan from `shardproof collect`, use `--manifest plan.json` in place of `--pytest-collection collected.txt --shards 2`.

## Use it in your suite

The `parallel` extra includes pytest-split and pytest-xdist. Run these commands from the root of a project with at least two tests.

```bash
python -m pip install "pytest-shardproof[parallel]==0.1.0b13"
shardproof collect --shards 2 --output plan.json
pytest --splits 2 --group 1 --shardproof-manifest plan.json --shardproof-output first.json
pytest --splits 2 --group 2 --shardproof-manifest plan.json --shardproof-output second.json
shardproof verify --manifest plan.json --reports first.json second.json --strict
```

For manual splits, pass `--shardproof-shard 1` or `--shardproof-shard 2` alongside your own test selection instead of the pytest-split options.

Use the same plan, checkout, Python environment and CI attempt for all jobs. Keep the pytest exit status of every job. Verification only checks distribution. A skipped or failed attempt is accounted for. A missing report makes verification incomplete.

An incomplete run exits with 2. A mismatch exits with 1 in strict mode and warns otherwise. Use `--summary-only` to hide test IDs in verification logs. Keep raw JSON private if your parameters include sensitive data.

Beta software. Python 3.11+ and pytest 8.2 to 9.x. MIT licensed.

[GitHub Actions example](https://github.com/bojieitsit/shardproof/blob/main/.github/workflows/shards.yml) · [Troubleshooting](https://github.com/bojieitsit/shardproof/blob/main/docs/troubleshooting.md) · [Report a bug](https://github.com/bojieitsit/shardproof/issues/new/choose)
