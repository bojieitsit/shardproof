# Compare two test runs

The number of passing tests can stay the same while an important test disappears. Compare a complete run on the base revision with a complete run of the same suite on the current revision. A single CI job on each side is enough.

To run this check in CI, [compare a pull request with GitHub Actions](github-actions-diff.md).

Use the same environment, reporter settings and filters. Check job completion separately. A cancelled job can leave a well-formed report containing only some of the tests. Keep the original test exit codes visible.

## Try it offline

Download [shardproof-diff.pyz](https://github.com/bojieitsit/shardproof/releases/download/v0.1.0b10/shardproof-diff.pyz) and [SHA256SUMS](https://github.com/bojieitsit/shardproof/releases/download/v0.1.0b10/SHA256SUMS) into the same directory. Check the archive with `grep '  shardproof-diff.pyz$' SHA256SUMS | shasum -a 256 -c -`. Run `python3 -IS shardproof-diff.pyz --help` with Python 3.9 or later. The checker reads local reports and needs only the standard library.

To try the sample files, build the same archive from the repository root.

```bash
python3 -IS scripts/build_diff.py
python3 -IS dist/shardproof-diff.pyz junit \
  --base examples/diff/base.xml --current examples/diff/current.xml
```

The [base report](../examples/diff/base.xml) and [current report](../examples/diff/current.xml) both show three passes.

| Test | Base | Current | What to check |
| --- | --- | --- | --- |
| `testRefund` | Passed | Absent | Was it renamed, deleted or filtered out? |
| `testTax` | Passed | Skipped | Was the skip intentional? |
| `testSearch`, `testSort` | Absent | Passed | These additions account for the higher total. |
| `testPay` | Passed | Passed | No change. |

With the Python package, replace `python3 -IS dist/shardproof-diff.pyz` with `shardproof diff`. Run `python -m pip install pytest-shardproof==0.1.0b10` in a Python 3.11+ virtual environment. Only the comparison step needs Shardproof.

## Compare JUnit XML

For pytest, save `pytest --junitxml=main.xml` output from your base revision and `pytest --junitxml=pr.xml` output from the PR. You can also use existing XML from other reporters with stable IDs.

```bash
shardproof diff junit --base main.xml --current pr.xml
```

Each ID is the exact pair of `classname` and `name`, including parameter values. Changing a prefix, a parameter label or the pytest root can change IDs. A JUnit skip describes what the reporter wrote. For example, pytest can encode an expected failure as `<skipped>`.

If a suite's declared test count differs from the number of testcase rows, the comparison stops. Verify the files independently before using `--allow-count-mismatch`. This option compares the available rows and preserves a warning for every affected report. It cannot recover absent rows.

## Playwright

Save the complete JSON reporter output for each revision. Use the same Playwright Test version and project selection. Supply execution reports on both sides. Use a `--list` inventory to [check selection or distribution](playwright.md) separately.

```bash
shardproof diff playwright --base main.json --current pr.json
```

For a two-browser example, use `examples/playwright/reports/base.json` and `examples/playwright/reports/current.json`. Both runs finished successfully. The current run excludes the refund test in Chromium and WebKit. Detailed JSON represents each ID as an array of the project ID, file, nested describe titles and test title.

With multiple reports, supply every native shard on each side and set `--reports-per-run`. Retries and moves across shards do not create new IDs. Review renames, file moves and changes to shared filters. See the [report requirements](playwright.md#limits).

## Compare Xcode results

On a Mac with Xcode, use two result bundles.

```bash
shardproof diff xcode --base Main.xcresult --current PR.xcresult
```

For an offline example on any platform, compare the [recorded exports](../examples/ios/exports) from two deliberately different selections.

```bash
python3 -IS dist/shardproof-diff.pyz xcode \
  --base examples/ios/exports/shipping.json \
  --current examples/ios/exports/drift.json
```

Both exports contain two passing functions. The second replaces `ShippingTests/threshold()` with `CartTests/testTwoItems()`. Export your own files with `xcrun xcresulttool get test-results tests --path Main.xcresult > main.json` and repeat for the PR.

Xcode IDs include the test bundle and function identifier. Parameterized Swift Testing functions count once. Use one test plan, configuration and destination profile across both runs. Different simulator instances are fine. The checker cannot verify that the same filters were used. To review explicit selections before a build, [compare the test plans](xcode.md#compare-test-plans).

## Compare multiple reports

Keep the files from each run in a separate directory. Set `--reports-per-run` from the planned number of reports. The default is one. You can repeat either input option or pass quoted globs.

```bash
shardproof diff junit --reports-per-run 3 \
  --base 'main/*.xml' --current 'pr/*.xml' \
  --summary-only --markdown summary.md --json details.json
```

Each side counts distinct IDs across its reports. An ID can move between jobs without triggering a change. To check for overlapping jobs within a run, use [JUnit overlap](junit.md), [Playwright distribution](playwright.md) or [Xcode distribution](xcode.md).

## Read the result

| Result | Default exit | Strict exit | Meaning |
| --- | ---: | ---: | --- |
| `PASSED` | 0 | 0 | No base ID disappeared or became skipped. Additions alone pass. |
| `MISMATCH` | 0 with a warning | 1 | At least one base ID is absent or newly skipped. Review intentional removals and renames. |
| `INCOMPLETE` | 2 | 2 | The comparison could not be established. Recover the inputs before interpreting changes. |

Missing, empty, unreadable or reused files, unexpected report counts, incompatible Xcode or Playwright profiles and zero shared IDs yield an incomplete comparison. Test failures remain the responsibility of the original jobs.

The terminal shows up to 20 IDs per group. Use `--summary-only` for shared logs. The Markdown summary contains counts only. Keep detailed JSON private because names and test parameters can contain sensitive data.

In `shardproof.diff.v1`, `base_unique` and `current_unique` count distinct reported IDs. `missing` lists base IDs absent from all current reports. `added` lists current IDs absent from all base reports. `newly_skipped` lists IDs with at least one non-skip record in the base and only skips in the current run. All five fields are `null` on incomplete comparisons. IDs absent from both runs are invisible. Use an independent test inventory to check completeness.
