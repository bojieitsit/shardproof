# Check Playwright Test runs

A green Playwright run can miss a test in one browser. Choose the check that matches the evidence you have.

- **Before execution.** [Check the scheduled jobs](#check-selection-before-running-tests) against the full list without installing browsers. Requires beta 10 or later.
- **One run.** Compare an independent, unsharded test list with one report per job. Find missing, unexpected and duplicated tests.
- **Two runs.** [Compare the base and current reports](diff.md#playwright) to find tests that disappeared or became skipped. A single job per revision is enough.

These checks read files locally. The test jobs can use Playwright's built-in [JSON reporter](https://playwright.dev/docs/test-reporters#json-reporter). Keep the original test exit codes visible. A complete distribution can still include failures and skips.

## Replay the example

The [cart example](../examples/playwright) has five tests in each of two projects, Chromium and WebKit. Run these commands from the Shardproof checkout with Python 3.9 or later. No browser, npm package or Python dependency is needed for replay.

```bash
python3 -IS scripts/build_playwright.py
python3 -IS scripts/build_diff.py
reports=examples/playwright/reports
python3 -IS dist/shardproof-playwright.pyz --plan "$reports/list.json" --shards 2 \
  --reports "$reports/first.json" "$reports/second.json" --strict
python3 -IS dist/shardproof-diff.pyz playwright \
  --base "$reports/base.json" --current "$reports/current.json"
```

The first check accounts for **10 IDs across 12 attempts**. Two tests pass on retry, two are skipped and six pass on their first attempt. The second check finds **two missing IDs**. The current run deliberately filters out `offers a refund` in both browsers. Both runs exited successfully.

The checked-in JSON files are reduced exports from Playwright Test 1.66.1. To generate fresh reports, run `cd examples/playwright`, `npm ci` and `npx playwright install chromium webkit`, then use the commands below. To reproduce the two-run comparison, also save a full run as `base.json` and a run with `--grep-invert 'offers a refund'` as `current.json`.

## Check selection before running tests

To try your own split, [build a local command](https://bojieitsit.github.io/shardproof/#playwright) with the shard fractions from CI. If each job selects a single project, enter that project name and repeat for each project. The command uses Bash or zsh and the Playwright binary in `node_modules/.bin`.

Use `--lists` (alias `--list`) or the [`playwright-lists` action input](#github-actions) with Shardproof 0.1.0b10 or later. From the repository root, replay the two job lists offline with Python 3.9+.

```bash
python3 -IS scripts/build_playwright.py
checker="$PWD/dist/shardproof-playwright.pyz"
reports=examples/playwright/reports
python3 -IS "$checker" --plan "$reports/list.json" --shards 2 \
  --lists "$reports/list-1.json" "$reports/list-2.json" --strict
```

Expect 10 distinct selected IDs and no overlaps. Playwright marks listed tests as skipped in JSON. Shardproof uses these files only to check selection. Use [execution reports](#check-your-suite) to check what actually ran.

To check your own matrix, keep `checker` set and change into a trusted Playwright project with dependencies installed. Generate one full inventory and add [`--list`](https://playwright.dev/docs/test-cli) to each scheduled job's test command. Keep the actual shard fractions, filters and configuration. Discovery loads project code.

```bash
out=$(mktemp -d) || exit 2
unset PLAYWRIGHT_JSON_ONLY_FAILURES PLAYWRIGHT_JSON_OUTPUT_FILE
PLAYWRIGHT_JSON_OUTPUT_NAME="$out/full.json" npx playwright test --list --reporter=json >/dev/null || exit 2
for part in 1/2 2/2; do
  PLAYWRIGHT_JSON_OUTPUT_NAME="$out/job-${part%/*}.json" \
    npx playwright test --list --reporter=json --shard="$part" >/dev/null || exit 2
done
python3 -IS "$checker" --plan "$out/full.json" --shards 2 \
  --lists "$out/job-*.json" --strict --summary-only --json "$out/selection.json"
```

Set `--shards` to the number of scheduled jobs for the same project selection. For a matrix of three browsers and three jobs per browser, repeat the check with `--project=chromium`, `--project=firefox` and `--project=webkit` on both the full list and job lists. Use `--shards 3` each time. The [GitHub matrix job count](https://docs.github.com/en/actions/reference/workflows-and-actions/contexts#strategy-context) includes all nine jobs.

Try `1/4 2/4` in the loop with the cart example and a fresh output directory. Keep `--shards 2`. Both job lists arrive, but shards 3 and 4 have no scheduled job. The check finds five unselected IDs and returns 1 in strict mode.

- **MISMATCH** warns by default. With `--strict`, unscheduled native shards, unselected IDs, overlaps or unexpected IDs return 1.
- **INCOMPLETE** returns 2 if a job list is absent, repeated, invalid or incompatible. An empty numbered shard is valid. Every list must declare the same native total. Supply one native shard per job, including `1/1` for one job.
- The private `shardproof.playwright.selection.v1` JSON includes `unscheduled_shards`, `unselected`, `duplicates` and `unexpected`. These fields are null on incomplete checks. Test IDs are arrays of project ID, file, nested titles and test title. No attempt or outcome counts are inferred.

### When every job lists the full suite

If a job's JSON has `config.shard: null`, check whether `config.argv` puts `--shard` after a standalone `--`. Playwright stops parsing options at that separator. Starting in beta 11, Shardproof points out this argument order when a job needs a shard number. It reports `INCOMPLETE` (exit 2) without printing the command line.

For a `test:e2e` script that runs `playwright test` directly, [pnpm forwards arguments after the script name](https://pnpm.io/10.x/cli/run). Compare the lists without launching browsers.

```diff
- pnpm test:e2e --list --reporter=json -- --shard=1/3
+ pnpm test:e2e --list --reporter=json --shard=1/3
```

Keep `--list` before any separator. If a wrapper consumes `--`, check the arguments reaching Playwright before changing the script. Regenerate the full list and all job lists, then verify the split again. [See the Smart Sentinel Eye example](../README.md#playwright-examples).

## Check your suite

Install [pytest-shardproof](https://pypi.org/project/pytest-shardproof/0.1.0b11/) with `python -m pip install pytest-shardproof==0.1.0b11` in a Python 3.11+ virtual environment. Only the verification job needs it.

From your Playwright project, save the [test list](https://playwright.dev/docs/test-cli) before applying [sharding](https://playwright.dev/docs/test-sharding). Use a fresh private directory and the same revision, configuration, selected projects and shared filters throughout.

```bash
out=$(mktemp -d) || exit 2
unset PLAYWRIGHT_JSON_ONLY_FAILURES PLAYWRIGHT_JSON_OUTPUT_FILE
PLAYWRIGHT_JSON_OUTPUT_NAME="$out/list.json" npx playwright test --list --reporter=json >/dev/null || exit 2
PLAYWRIGHT_JSON_OUTPUT_NAME="$out/first.json" npx playwright test --shard=1/2 --reporter=json
PLAYWRIGHT_JSON_OUTPUT_NAME="$out/second.json" npx playwright test --shard=2/2 --reporter=json
shardproof playwright --plan "$out/list.json" --shards 2 \
  --reports "$out/first.json" "$out/second.json" --strict
```

In CI, keep each test command in its own job and collect the files from the same run attempt. Derive `--shards` from the intended matrix size. Multiple files require native shard numbers. Shardproof reads `config.shard`, so file order does not matter. One unsharded execution report works with `--shards 1`. The CLI accepts quoted globs restricted to the intended result files. Exclude the test list.

For an offline check without installing pytest, download [shardproof-playwright.pyz](https://github.com/bojieitsit/shardproof/releases/download/v0.1.0b11/shardproof-playwright.pyz) and [SHA256SUMS](https://github.com/bojieitsit/shardproof/releases/download/v0.1.0b11/SHA256SUMS) into the same directory. Check it with `grep '  shardproof-playwright.pyz$' SHA256SUMS | shasum -a 256 -c -`. Replace `shardproof playwright` with `python3 -IS shardproof-playwright.pyz` on Python 3.9+.

## GitHub Actions

Provide one literal path per line. The action hides IDs by default and writes counts to the job summary. It requires Bash and Python 3.9+.

Before installing browsers, generate the full and sharded JSON lists in a fresh directory as above. For files in `plan/`, add this step.

```yaml
- name: Check the scheduled test selection
  uses: bojieitsit/shardproof@ad7a370b8508eee43078c66cd69651b397b6d8be
  with:
    playwright-plan: plan/full.json
    shards: 2
    playwright-lists: |
      plan/job-1.json
      plan/job-2.json
    strict: true
```

After the tests, download the inventory and both execution reports onto one runner. Supply `results` in a separate step.

```yaml
- name: Verify the Playwright split
  uses: bojieitsit/shardproof@ad7a370b8508eee43078c66cd69651b397b6d8be
  with:
    playwright-plan: plan/list.json
    shards: 2
    results: |
      first/report.json
      second/report.json
    strict: true
```

See the [Chromium workflow](../.github/workflows/playwright.yml) for an executable example and the [comparison step](github-actions-diff.md#use-playwright-json) for pull requests.

## Interpret the execution check

- **PASSED** returns 0. Each planned ID occurs in exactly one job. A retry in that job increases the recorded attempt count. The outcome counts describe the final classification of each ID in each job.
- **MISMATCH** warns by default and returns 1 with `--strict`. Review missing IDs, unexpected IDs and IDs found in multiple shards. Shared setup projects can cause intentional overlap.
- **INCOMPLETE** returns 2. A missing shard, reused shard number, incompatible profile or invalid execution report makes the missing count unknown. Invalid arguments and invalid plans also return 2. Check the exit status before reading output files.

Use `--summary-only` for shared logs and `--markdown summary.md` for a counts-only table. The private `--json details.json` output uses `shardproof.summary.v1`. IDs are JSON array strings containing the project ID, root suite file, nested describe titles and test title. The array preserves title boundaries. Line numbers and reporter-generated spec IDs can change without a test being removed. On incomplete checks, an empty `missing` array does not establish that all tests ran.

## Limits

- Use full JSON from Playwright Test, with matching versions and project IDs and names. When present, the selected projects and configured browser names must also match. Confirm devices, browser versions and other settings separately. Keep `repeatEach` at 1. Retries are supported. Individual failures, expected failures, explicit skips and flaky outcomes count as reported tests.
- Supply the original files from each job. Avoid merged reports, blob archives, HTML, failure-only output and partial reruns. An environment override such as `PLAYWRIGHT_JSON_ONLY_FAILURES` can hide tests without leaving a flag in the JSON.
- Interrupted or unexecuted tests, report-level errors and inconsistent statistics prevent a complete check. A native numbered shard may legitimately be empty. Confirm completion, revision, run identity and filters independently. A selection excluded from both the plan and all results remains invisible.
- Raw Playwright reports can include paths, parameters, logs and attachments. Restrict access to CI artifacts and keep raw reports and detailed output out of source control.
