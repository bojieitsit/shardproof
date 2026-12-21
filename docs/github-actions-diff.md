# Compare a pull request with GitHub Actions

Find missing and newly skipped tests when CI still passes. The comparison works with one file per revision or a fixed set of files from each run. It reads local reports and writes a job summary. It needs Bash and Python 3.9+ on the runner. No pip install, service account or write permission is required for the comparison.

These examples pin the [comparison implementation](https://github.com/bojieitsit/shardproof/tree/ad35f1527e520002d584170ea8b461734dc7c5cf). JUnit and Xcode comparisons require `v0.1.0b8` or later. Playwright requires `v0.1.0b9` or later. You can also [compare reports locally](diff.md). The separate Xcode Marketplace action has its own release schedule.

## Already have reports?

Download the reports into separate directories in the comparison job. Use the same suite, filters, reporter and environment on both revisions.

```yaml
- name: Check for missing tests
  id: diff
  uses: bojieitsit/shardproof@ad35f1527e520002d584170ea8b461734dc7c5cf
  with:
    compare: junit
    base-reports: base/tests.xml
    current-reports: current/tests.xml
```

By default, a missing ID or a new skip produces a warning. A rename can show up as one missing ID and one addition. Start with warnings while reviewing the changes. Set `strict: true` to fail on a mismatch. Missing, invalid or incompatible reports fail in both modes.

## Run both revisions automatically

Save this as `.github/workflows/test-diff.yml` in a pytest project. Adjust the dependency installation and test command to match your suite. If CI already tests the proposed merge, reuse that job's XML and add only the base run and comparison. [Shardproof's CI](../.github/workflows/ci.yml) reuses the Linux run.

```yaml
name: Compare tests
on: pull_request
permissions:
  contents: read

jobs:
  tests:
    runs-on: ubuntu-latest
    strategy:
      fail-fast: false
      matrix:
        side: [base, current]
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1
        with:
          ref: ${{ matrix.side == 'base' && github.event.pull_request.base.sha || github.sha }}
          persist-credentials: false
      - uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0
        with:
          python-version: "3.14"
      - run: python -m pip install ".[dev]"
      - run: python -m pytest -q --junitxml=tests.xml
      - uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9
        with:
          name: ${{ matrix.side }}-${{ github.run_attempt }}
          path: tests.xml
          retention-days: 1
          if-no-files-found: error

  compare:
    needs: tests
    runs-on: ubuntu-latest
    steps:
      - uses: actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333
        with:
          name: base-${{ github.run_attempt }}
          path: base
      - uses: actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333
        with:
          name: current-${{ github.run_attempt }}
          path: current
      - uses: bojieitsit/shardproof@ad35f1527e520002d584170ea8b461734dc7c5cf
        with:
          compare: junit
          base-reports: base/tests.xml
          current-reports: current/tests.xml
```

The base job checks out the PR's exact base commit. The current job tests the [proposed merge](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#pull_request). The comparison runs in a separate job after both tests succeed. It has no project checkout. Keep the original test jobs required.

Artifact names include [the workflow attempt](https://docs.github.com/en/actions/reference/workflows-and-actions/contexts#github-context). Re-run all jobs together to produce both reports for a new attempt. Raw reports can include test parameters and captured logs. Upload them only when everyone with artifact access may read them.

## Use Playwright JSON

Download one complete Playwright Test JSON report per revision. Use the same project selection and version in both runs.

```yaml
- uses: bojieitsit/shardproof@ad35f1527e520002d584170ea8b461734dc7c5cf
  with:
    compare: playwright
    base-reports: base/tests.json
    current-reports: current/tests.json
```

For multiple native shards per run, use `reports-per-run` and list one path per line on each side. To catch missing or overlapping tests within one run, use [a separate step with the full list](playwright.md#github-actions).

## Use Xcode results

On macOS, supply a separate `.xcresult` bundle for each revision. For a Linux comparison, export the results on each Mac with `xcrun xcresulttool get test-results tests --path Run.xcresult > tests.json`. Upload each JSON file from its original job, then use the same download steps as above.

```yaml
- uses: bojieitsit/shardproof@ad35f1527e520002d584170ea8b461734dc7c5cf
  with:
    compare: xcode
    base-reports: base/tests.json
    current-reports: current/tests.json
```

Match the plan, configuration and destination profile. Parameterized Swift Testing functions count once. See [Xcode limits](diff.md#compare-xcode-results) and [plan changes before a build](github-actions-xcode.md#compare-test-plans).

## Multiple reports per run

Set `reports-per-run` from the planned number of files on each side. The default is one. Supply one literal path per line. Spaces are supported. Glob patterns are not expanded.

```yaml
- uses: bojieitsit/shardproof@ad35f1527e520002d584170ea8b461734dc7c5cf
  with:
    compare: junit
    reports-per-run: 2
    base-reports: |
      base/first.xml
      base/second.xml
    current-reports: |
      current/first.xml
      current/second.xml
```

Moving a test between jobs is fine. Use a separate [distribution check](junit.md) to detect overlap within a run. For JUnit, a mismatch between suite counters and actual rows stops the comparison. Only use `allow-count-mismatch: true` after independently validating the reports. The summary retains the warning.

## Read the summary

The [job summary](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-commands#adding-a-job-summary) shows counts only. The log hides IDs by default. Set `summary-only: false` only when individual test IDs are safe to share.

| Output | Meaning |
| --- | --- |
| `status` | `passed`, `mismatch`, `incomplete` or `error` for invalid action inputs |
| `exit-code` | 0 on success or warning, 1 for a strict mismatch, 2 for an incomplete comparison or input error |
| `missing-count` | Base IDs absent from all current reports |
| `newly-skipped-count` | Previously reported with a non-skip outcome, now reported only as skipped |
| `added-count` | Current IDs absent from all base reports |

Use `steps.diff.outputs.status` with the first example. All three counts are `unknown` when the comparison is incomplete. An input error produces no counts. A report alone cannot prove why a test disappeared or detect a test absent from both runs.
