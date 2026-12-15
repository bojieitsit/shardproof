# Verify Xcode jobs in GitHub Actions

Run Shardproof once after all test jobs finish. The action compares the enabled functions in a flat Xcode enumeration with the recorded XCTest and Swift Testing functions in each job. It uses Python 3.9+ from the runner with no pip installation or app dependency.

## Add a verification step

With the plan and the two result files in your workspace, add this step to the verification job.

```yaml
- uses: bojieitsit/shardproof@v0.1.0b1
  id: distribution
  with:
    plan: plan.json
    shards: 2
    results: |
      first.json
      second.json
    strict: true
```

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
    - uses: bojieitsit/shardproof@v0.1.0b1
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
| `passed` | 0 | 0 | Every planned ID has one recorded attempt. |
| `mismatch` | 0 with a warning | 1 | At least one ID is missing, unexpected or repeated. |
| `incomplete` | 2 | 2 | A result is absent, invalid or incompatible. |
| `error` | 2 | 2 | An input or the enumeration is invalid. |

Failed and skipped functions count as attempts. Keep every original test job as a required check. See the [integration workflow](../.github/workflows/xcode.yml) for examples using the repository's exported Xcode results.
