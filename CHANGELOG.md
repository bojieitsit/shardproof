# Changelog

## 0.1.0b13

- [Group pytest reports](docs/junit.md#group-pytest-reports) by revision, Python, pytest, platform, CI run and attempt, and the actual `-m` and `-k` expressions. Record a compact count plan with `pytest --collect-only --shardproof-count-plan=plan.json` and add `--shardproof-sidecar` to each job that writes JUnit XML.
- Use `shardproof junit --count-plans` or the standalone JUnit checker to compare distinct IDs within each group. Missing metadata, changed XML or an incomplete set of shards produces `INCOMPLETE`. Try the [manual GitHub Actions example](.github/workflows/junit-pilot.yml) with an advisory final job.

## 0.1.0b12

- [Check a known test count](docs/junit.md#check-an-expected-count) across existing JUnit XML reports with `--expected-count N --shards K`. The CLI and standalone checker flag too few or too many unique IDs, even without overlaps or a separate collection job. The new `shardproof.junit.count.v1` result keeps missing and unexpected IDs unknown.

## 0.1.0b11

- [Explain why Playwright ignored a shard option](docs/playwright.md#when-every-job-lists-the-full-suite) when a job needs a shard number and the JSON shows `--shard` after a standalone `--`. Selection, execution and run comparisons still return `INCOMPLETE` (exit 2). The diagnostic keeps command arguments private.

## 0.1.0b10

- [Check Playwright selection before running tests](docs/playwright.md#check-selection-before-running-tests) with `shardproof playwright --lists` or the `playwright-lists` action input. Compare one native shard list per scheduled job with a full inventory. Report unscheduled shards, unselected IDs, overlaps and unexpected IDs separately from execution results.

## 0.1.0b9

- [Verify Playwright Test shards](docs/playwright.md) against an unsharded JSON list. Track projects and nested titles separately, count retries as attempts and flag tests reported by multiple jobs.
- [Compare Playwright runs](docs/diff.md#playwright) for missing, newly skipped and added IDs. Use `shardproof diff playwright` or the standalone diff checker.
- Use `playwright-plan` or `compare: playwright` in the repository's [GitHub Action](docs/playwright.md#github-actions). Replay the Chromium and WebKit example offline with Python 3.9+.

## 0.1.0b8

- [Compare JUnit or Xcode results in GitHub Actions](docs/github-actions-diff.md). Review missing, newly skipped and added IDs in a counts-only job summary. The repository's own PR checks compare the base commit with the proposed merge.

## 0.1.0b7

- [Compare two runs](docs/diff.md) with `shardproof diff junit` or `shardproof diff xcode`. One report per run is enough. Find IDs missing from the current reports, new skips and additions even when the total increases.
- Build `shardproof-diff.pyz` with Python 3.9+ for offline comparisons without pytest. Use `--summary-only` for shared logs, `--markdown` for counts and `--json` for private details in `shardproof.diff.v1`.

## 0.1.0b6

- [Compare two Xcode test plans](docs/xcode.md#compare-test-plans) before building an app. Removed method selectors warn by default and fail with `--strict`, even when the new plan is longer. Incomparable plans return 2 with unknown counts. Detailed reports use `shardproof.xcode.plan.v1`.
- [Check a pull request](docs/github-actions-xcode.md#compare-test-plans) with the `base-plan` and `current-plan` inputs. Use separate steps for selection changes and actual job results.
- [Replay public CI cases](docs/field-checks.md) including Sentry Cocoa, Datadog and LiteLLM.

## 0.1.0b5

- Compare existing pytest JUnit XML files with [an independent collection](docs/junit.md#check-a-pytest-collection) in a final CI step. Use `--pytest-collection` with `--shards` or pass a Shardproof `--manifest`. Missing, unexpected and overlapping tests can fail the check with `--strict`. XML-only checks keep their original output.

## 0.1.0b4

- Find overlapping test IDs in existing [JUnit XML reports](docs/junit.md) with `shardproof junit` or a standalone Python archive. The check compares reported IDs only. Without a plan, missing tests remain unknown.

## 0.1.0b3

- Count a Swift Testing function once when Xcode groups [different arguments under the same display label](docs/xcode.md#swift-arguments-with-the-same-display-label). Shardproof checks the argument identifiers before accepting those groups. Explicit iterations and ambiguous repetitions still produce `INCOMPLETE`.

## 0.1.0b2

- Read [hierarchical Xcode enumerations](docs/xcode.md#empty-xctest-classes) with `--plan`. In this format an empty XCTest class contributes no tests. Nested suites, top-level Swift tests and disabled branches keep their selection semantics. Flat plans remain supported.
- Keep all inputs when CI scripts repeat `--results` for Xcode or `--reports` for pytest. Earlier versions checked only the last group, which could hide extra jobs or missing reports even with `--strict`. With 0.1.0b1, pass every path after a single flag.
- Verify mixed XCTest and Swift Testing jobs on Xcode 27.3. Add a [Swift Testing UI example](examples/ios-ui/README.md) with a real button tap and an offline replay. Both examples work with Shardproof 0.1.0b1.

## 0.1.0b1

- Discard interrupted collections and mark interrupted test runs as `INCOMPLETE` even when `pytest.exit()` returns 0 or 1. Another job covering the remaining IDs can no longer hide that interruption.
- Preserve test IDs with `--dist=loadgroup` on older pytest-xdist versions, including parameter values containing `@`.
- Recognize the optional `pytest-subtests` plugin on pytest 8. Count each collected parent once, just as with built-in subtests on pytest 9.
- Add a [simulator check](examples/ios/README.md#check-a-local-xcode-installation) that compares actual result bundles and exported JSON against the same expected split. Verified on [Xcode 16.4 and 26.6](https://github.com/bojieitsit/shardproof/actions/runs/49535131566) and locally on Xcode 27.2.

## 0.1.0a4

- Check XCTest and Swift Testing jobs with `shardproof xcode`. Compare a flat test enumeration with independent `.xcresult` bundles or exported JSON.
- Install the standalone checker with Homebrew or use the [GitHub Action](docs/github-actions-xcode.md). Both work without pytest.
- Replay a [mixed iOS test suite](examples/ios/README.md) and see how a deliberate overlap in a local SnapKit run preserved all 31 passes.

## 0.1.0a3

- Fix false `INCOMPLETE` results for pytest 9 subtests in serial and local xdist runs. Each collected parent counts once, and failed subtests contribute to its outcome.
- Add a [reproducible SymPy example](docs/sympy.md) showing how two successful jobs can miss a test while preserving the total.

## 0.1.0a2

- Use Shardproof as the project name and `pytest-shardproof` as the Python package name.
- Run an isolated example from an installed wheel with `shardproof demo`.
- Support `python -m pytest_shardproof` for suites that import modules from the project root.
- Guard output files against path aliases, directory changes during pytest execution and accidental overwrites.
- Reject stale report bundles from a different known Git revision.
- Exercise minimum supported plugin versions in CI.

## 0.1.0a1 · Local prototype

- Collect pytest IDs, record per-shard attempts and verify distribution across jobs.
- Support manual splits, pytest-split and local pytest-xdist workers.
- Report missing, unexpected and repeated IDs in the terminal and JSON, with a counts-only Markdown summary.
