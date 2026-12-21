# Collect a plan and reports

Preserve the project's splitter, filters and original job checks. Collection can execute project hooks or build steps. Work in a trusted checkout. Share one plan across jobs and use a new set of paths per attempt.

## Playwright

Use the project's locked Playwright Test version. Collect a full inventory and repeat each scheduled command with `--list --reporter=json`. Preserve the actual shard fractions, shared filters and project selection. Audit separate browser matrices one browser at a time.

```bash
out=$(mktemp -d) || exit 2
unset PLAYWRIGHT_JSON_ONLY_FAILURES
PLAYWRIGHT_JSON_OUTPUT_NAME="$out/full.json" npx playwright test --list --reporter=json >/dev/null || exit 2
for part in 1/2 2/2; do
  PLAYWRIGHT_JSON_OUTPUT_NAME="$out/job-${part%/*}.json" npx playwright test --list --reporter=json --shard="$part" >/dev/null || exit 2
done
shardproof playwright --plan "$out/full.json" --shards 2 --lists "$out/job-*.json" \
  --strict --summary-only --json "$out/selection.json"
```

Keep the number of scheduled jobs independent of the denominator in the test commands. To verify execution, collect fresh reports without `--list` and supply them to `--reports`.

## Xcode

On macOS, install the standalone checker if needed.

```bash
brew tap bojieitsit/shardproof https://github.com/bojieitsit/shardproof.git
brew install bojieitsit/shardproof/shardproof-xcode
```

Use the test jobs' project or workspace, scheme, build, destination and test plan. For example, with the scheme and destination set in the environment, enumerate once before applying job-specific selectors.

```bash
xcodebuild test -scheme "$SCHEME" -destination "$DESTINATION" \
  -enumerate-tests -test-enumeration-style flat \
  -test-enumeration-format json -test-enumeration-output-path "$PWD/plan.json"
```

If the flat plan lists an empty XCTest class, use `-test-enumeration-style hierarchical` with the 0.1.0b6 CLI. Reproduce the same build and shared filters. Keep the original plan for comparison.

Add `-resultBundlePath "$PWD/first.xcresult"` to job 1 and use a distinct path for each other job. Keep bundles separate. To verify elsewhere, export each bundle on its originating Mac.

```bash
xcrun xcresulttool get test-results tests --path first.xcresult > first.json
```

Use matching device models, architectures, OS versions and test configurations. Explicit retries or multiple destinations can make the reports incomplete. See the [CI artifact example](https://github.com/bojieitsit/shardproof/blob/main/docs/github-actions-xcode.md#pass-artifacts-between-jobs).

## pytest

If report files live outside the checkout, pass paths as `--shardproof-manifest="$PLAN"` and `--shardproof-output="$REPORT"`. Check that pytest uses the same root directory for collection and recording.

Use the project's Python 3.11+ test environment. Install `pytest-shardproof==0.1.0b6` if needed. The `parallel` extra includes pytest-split and pytest-xdist. The example uses two existing pytest-split groups in the same environment.

```bash
python -m pytest_shardproof collect --shards 2 --output plan.json -- tests
```

Give both jobs the same manifest. Keep the same root, revision, Python and pytest versions, ordered input paths, shared selection flags and timing data. Run each command in its own job.

```bash
python -m pytest tests --splits 2 --group 1 \
  --shardproof-manifest plan.json --shardproof-output shard-1.json
```

```bash
python -m pytest tests --splits 2 --group 2 \
  --shardproof-manifest plan.json --shardproof-output shard-2.json
```

For manual splits, replace `tests --splits 2 --group 1` with the first job's selected paths or IDs and `--shardproof-shard 1`. Use the corresponding selection and number for each job. Local xdist jobs can keep their existing `-n` setting. Use the same entry point style for collection and execution.

Return to [Verify](../SKILL.md#verify) with all reports, including those from failed test jobs.
