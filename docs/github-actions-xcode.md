# Verify Xcode jobs in GitHub Actions

To compare two revisions, [check Xcode results from a pull request](github-actions-diff.md#use-xcode-results). The examples below cover plan changes and distribution within a single run.

Use Shardproof to [review changes to a test plan](#compare-test-plans) before testing or to [check recorded results](#add-a-verification-step) after all jobs finish. To do both, use separate steps. The action needs Bash and Python 3.9+ on the runner. No pip installation or app dependency is required.

## Compare test plans

When a method disappears from an Xcode test plan, the next enumeration can omit it too. Compare the proposed `.xctestplan` against a trusted baseline to catch the change in the pull request. This check runs on Linux without building your app.

Save this as `.github/workflows/test-plan.yml` and replace `Plans/Shop.xctestplan` in both paths. This workflow checks out the base commit and the proposed merge in separate directories. It runs the released action and reads the two files as data.

```yaml
name: Review Xcode test selections
on: pull_request
permissions:
  contents: read
jobs:
  compare:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1
        with:
          ref: ${{ github.event.pull_request.base.sha }}
          path: base
          persist-credentials: false
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1
        with:
          ref: ${{ github.sha }}
          path: proposed
          persist-credentials: false
      - uses: bojieitsit/shardproof@56a9721f72c52ac50ee3338827d925fb481ddc89
        id: selection
        with:
          base-plan: base/Plans/Shop.xctestplan
          current-plan: proposed/Plans/Shop.xctestplan
```

Use two version 1 plans with explicit `selectedTests` lists and matching targets and settings. A removed method selector triggers a warning, even if a different selector took its place. Adding methods alone passes. Set `strict: true` to fail on removals. Inspect `steps.selection.outputs.status` or the counts in the job summary. Check whether a removed method was renamed or intentionally excluded.

Plans using `skippedTests` and changes to whole-suite selections are outside this comparison. An incomplete comparison fails with exit code 2. To check which functions the jobs recorded, use the result check below.

## Try it without an app

The [demo workflow](../.github/workflows/try-xcode.yml) uses [Shardproof for Xcode](https://github.com/bojieitsit/shardproof-action) and [recorded UI test results](../examples/ios-ui/README.md) from Xcode 27.3. It runs on Linux and checks out only the public sample files. It does not build your app or run your tests.

You can [view the demo runs](https://github.com/bojieitsit/shardproof/actions/workflows/try-xcode.yml) or run a copy yourself.

1. Copy the workflow into `.github/workflows/try-xcode.yml` on the default branch of a repository where you can run Actions.
2. Open **Actions → Try Shardproof for Xcode → Run workflow**.
3. Compare the two UI test reports and the two plan comparisons on the run summary page.

| What the two jobs tested | Passing results | Unique functions | Verdict |
| --- | ---: | ---: | --- |
| Empty cart and button tap | 2 | 2 | `PASSED` |
| Empty cart twice | 2 | 1 | `MISMATCH` |

The workflow also compares [two sample test plans](../examples/plans). Removing a method warns and restoring it passes.

The UI example expects a warning on the second split. Open that step to see the missing `tapAddsItem()` and the duplicate `startsEmpty()`. The workflow succeeds only if both verdicts match the example.

For your suite, use the verification step below with your own reports. Leave out `strict: true` to start with a warning on mismatches. Missing or invalid reports still fail the check. Keep test IDs hidden unless the logs are safe to share.

## Add a verification step

With the plan and the two result files in your workspace, add this step to the verification job.

```yaml
- uses: bojieitsit/shardproof@v0.1.0b6
  id: distribution
  with:
    plan: plan.json
    shards: 2
    results: |
      first.json
      second.json
    strict: true
```

The [standalone action at `bojieitsit/shardproof-action@v0.1.0-beta.2`](https://github.com/bojieitsit/shardproof-action/tree/v0.1.0-beta.2) packages the same verifier as [Shardproof 0.1.0b6](https://github.com/bojieitsit/shardproof/tree/v0.1.0b6).

Both actions accept flat and hierarchical enumerations and recognize [Swift arguments that share a display label](xcode.md#swift-arguments-with-the-same-display-label). For [empty XCTest base classes](xcode.md#empty-xctest-classes), enumerate with `-test-enumeration-style hierarchical`.

Supply one literal path per line, in shard order. Paths may contain spaces. Shardproof numbers the jobs from 1. Set `shards` from the planned matrix size so a lost artifact cannot silently reduce the required count. On macOS with Xcode, you can pass separate `.xcresult` bundle paths directly. For a Linux verification job, export each bundle on its originating Mac.

## Pass artifacts between jobs

Use the [Xcode guide](xcode.md) to collect `plan.json` once for the complete selection, before applying shard filters. Use the same commit, test plan, configuration and simulator profile across jobs. This example assumes a job named `plan` and a job named `tests` with `matrix.shard` values 1 and 2.

Add the following step to `plan` after enumeration.

```yaml
- uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9
  with:
    name: xcode-plan-${{ github.run_attempt }}
    path: plan.json
    if-no-files-found: error
    retention-days: 1
```

In each `tests` job, run your original test command with `-resultBundlePath "$PWD/tests.xcresult"`. Keep the test step required. Set `strategy.fail-fast: false` on the matrix so other jobs can finish after a test failure. Export and upload the result in that same job.

```yaml
- name: Export Xcode test results
  if: ${{ !cancelled() }}
  env:
    SHARD: ${{ matrix.shard }}
  run: xcrun xcresulttool get test-results tests --path tests.xcresult > "shard-$SHARD.json"
- uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9
  if: ${{ !cancelled() }}
  with:
    name: xcode-shard-${{ github.run_attempt }}-${{ matrix.shard }}
    path: shard-${{ matrix.shard }}.json
    if-no-files-found: error
    retention-days: 1
```

Add this job under `jobs`. Each artifact downloads into its own directory. The verification job reads only the current workflow attempt's files.

```yaml
verify:
  needs: [plan, tests]
  if: ${{ !cancelled() && needs.plan.result == 'success' }}
  runs-on: ubuntu-latest
  permissions:
    contents: read
  steps:
    - uses: actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333
      with:
        name: xcode-plan-${{ github.run_attempt }}
        path: expected
    - uses: actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333
      with:
        pattern: xcode-shard-${{ github.run_attempt }}-*
        path: results
    - uses: bojieitsit/shardproof@56a9721f72c52ac50ee3338827d925fb481ddc89
      id: distribution
      with:
        plan: expected/plan.json
        shards: 2
        results: |
          results/xcode-shard-${{ github.run_attempt }}-1/shard-1.json
          results/xcode-shard-${{ github.run_attempt }}-2/shard-2.json
        strict: true
```

Use **Re-run all jobs** when retrying. Raw Xcode exports can include sensitive test data and file paths. Limit artifact access and retention.

## Interpret the result

The action writes a counts-only job summary and exposes `steps.distribution.outputs.status` and `steps.distribution.outputs.exit-code`. Set `summary-only: false` only if it is safe to show test IDs in the step log.

| Status | Default exit | With `strict: true` | Meaning |
| --- | ---: | ---: | --- |
| `passed` | 0 | 0 | No selector was removed, or every planned ID has one recorded attempt in the result check. |
| `mismatch` | 0 with a warning | 1 | A selector was removed, or at least one result ID is missing, unexpected or repeated. |
| `incomplete` | 2 | 2 | The selections cannot be compared or the results are incomplete. |
| `error` | 2 | 2 | The input combination or an input value is invalid. |

Failed and skipped functions count as attempts. Keep every original test job as a required check. See the [integration workflow](../.github/workflows/xcode.yml) for examples using the repository's exported Xcode results.

[Share feedback](https://github.com/bojieitsit/shardproof/issues/new?template=feedback.yml) on your setup or anything that stopped you. Please leave out private test names and files.
