# Compare runs or check a CI split with a coding agent

Ask your agent to verify a test split before changing the workflow. Give it the full plan, the planned number of jobs and the reports from one run. You can try this with the public examples below without granting access to a CI account.

## Install the skill

The [Shardproof skill](../.agents/skills/shardproof/SKILL.md) teaches an agent how to run the checker and interpret the evidence. It contains instructions only. Install the checker separately for [Xcode](xcode.md#install-on-macos), [Playwright](playwright.md) or [pytest](../README.md#check-a-suite).

**In this checkout**, Codex can discover `.agents/skills/shardproof` directly. Type `$shardproof` in a prompt to select it.

**For other projects**, send this prompt to Codex with the built-in skill installer.

```text
$skill-installer install https://github.com/bojieitsit/shardproof/tree/main/.agents/skills/shardproof
```

For a project-only install, copy the entire [skill directory](../.agents/skills/shardproof) from a checkout you trust into `.agents/skills/shardproof` at the target project's root. Include the `references` and `agents` subdirectories. If the skill does not appear, start a new session in that project. See [Codex skill discovery](https://developers.openai.com/codex/skills/).

For another client that supports [Agent Skills](https://agentskills.io/specification), use its skill directory and invocation syntax. The root [AGENTS.md](../AGENTS.md) is for contributors changing Shardproof itself. Leave it in this repository.

## Compare two runs

With the beta 7 package installed, try this from the repository root.

```text
Use $shardproof to compare examples/diff/base.xml with examples/diff/current.xml. Both have three passes. Which test disappeared and which became skipped? Do not edit the reports.
```

Expect one missing ID, one new skip and two additions. For your own reports, specify the revision, environment and expected report count on each side. [Read the comparison guide](diff.md) for what the result can establish.

## Review an Xcode test plan change

With [two test plans](xcode.md#compare-test-plans) and Shardproof 0.1.0b6 or later, try this from the repository root.

```text
Use $shardproof to compare examples/plans/base.xctestplan with examples/plans/current.xctestplan. Which method selector was removed? Keep the plans unchanged and explain what the comparison can prove about execution.
```

Expect one removal. In an actual pull request, verify the baseline revision and check for a rename before restoring a selector.

## Try the Xcode example

Open the Shardproof checkout with the Xcode CLI available. This prompt uses sanitized, recorded Swift Testing UI reports. You can also use `shardproof xcode` from the Python package.

```text
Use $shardproof to audit two Xcode jobs in examples/ios-ui/exports.
Use plan.json for both checks. Compare empty.json plus add.json
with empty.json plus repeat.json. These are public examples.
Which functions are missing or duplicated? Leave CI unchanged.
```

Both splits have two passing results. The first covers two distinct functions. The second repeats `startsEmpty()` and misses `tapAddsItem()`. The agent can identify the missing function from its ID. It cannot infer individual UI actions from a result count.

To reproduce the second verdict directly, run this from the repository root.

```bash
reports=examples/ios-ui/exports
out=$(mktemp -d "${TMPDIR:-/tmp}/shardproof.XXXXXXXX") || exit 2
shardproof-xcode --plan "$reports/plan.json" --shards 2 \
  --results "$reports/empty.json" "$reports/repeat.json" \
  --strict --summary-only --json "$out/result.json"
```

The expected exit code is 1. In the new JSON file, `status` is `mismatch`, `recorded` is 2 and `unique` is 1.

## Check a pytest project

After [collecting the plan and recording each job](../README.md#check-a-suite), open your own checkout at the matching revision. Adjust the paths to the current run.

```text
Use $shardproof to check .shardproof/plan.json against shard-1.json
and shard-2.json in the same directory. Report the distribution and
the pytest outcomes separately. If a report is missing, tell me what
to recover. Keep IDs private and do not rerun tests.
```

The equivalent command uses the same interpreter as the test jobs.

```bash
out=$(mktemp -d "${TMPDIR:-/tmp}/shardproof.XXXXXXXX") || exit 2
python -m pytest_shardproof verify --manifest .shardproof/plan.json \
  --reports .shardproof/shard-1.json .shardproof/shard-2.json \
  --strict --summary-only --json "$out/result.json"
```

If a job failed an assertion, a `passed` distribution can still be correct. Keep that job's failure visible. If a report is absent, recover it from the same attempt before changing selectors.

## Review Playwright reports

With beta 9 or later, try the [two-browser example](playwright.md) from the repository root.

```text
Use $shardproof to check first.json and second.json against list.json in examples/playwright/reports. Expect two shards. Did retries create overlap? Then compare base.json with current.json and identify the affected projects. Keep the files unchanged.
```

Expect 10 planned IDs, 12 attempts and no overlap. The second check finds the missing refund test in both Chromium and WebKit.

## Check existing JUnit XML

With the [standalone JUnit checker](junit.md) or `shardproof junit` from version 0.1.0b4 or later, an agent can check overlap offline.

```text
Use $shardproof to compare the two reports in examples/junit.
Which IDs appear in both jobs? Can you tell whether any tests
were omitted? Leave the reports and CI unchanged.
```

The XML-only checker reports one cross-job duplicate in `shardproof.junit.v1`. The missing count is unknown even if the overlap check passes.

With an independent total for the same selection, add [`--expected-count 4 --shards 2`](junit.md#check-an-expected-count) to the example in beta 12 or later. The `shardproof.junit.count.v1` result has three unique IDs and a `count_delta` of −1. A count alone cannot identify the missing case.

Starting with [0.1.0b5](junit.md#check-a-pytest-collection), add `--pytest-collection examples/junit/collected.txt --shards 2` to compare the same reports with the independent plan. The `shardproof.junit.pytest.v1` result identifies the missing JPY case. With real reports, confirm the collection came from the same revision, run and environment. An incomplete comparison leaves `missing` and `unexpected` as `null`.

For [grouped JUnit checks](junit.md#group-pytest-reports) in beta 13 or later, give the checker all expected count plans and keep every XML file beside its matching `.xml.json`. Read the overall status first. An unmatched report makes the check incomplete even if other groups passed. Keep filter expressions private.

## What to trust for Xcode and pytest plans

Use a fresh output path and check both the exit code and the `status` in `shardproof.summary.v1`. The table applies to the plan-based Xcode and pytest commands.

| Strict exit | Evidence | What the agent can conclude |
| ---: | --- | --- |
| 0 | `passed` | Each planned ID has one recorded attempt. Check failures and skips separately. |
| 1 | `mismatch` | Inspect `missing`, `unexpected`, `duplicates` across jobs and `repeats` within jobs. Without `--strict`, this can exit 0. |
| 2 | `incomplete` | Inspect `errors`. Even an empty `missing` list leaves the missing count unknown. |
| 2 | No new JSON | Check the arguments, plan and file access. Discard conclusions from old summaries. |

`--summary-only` hides test IDs in terminal output. Detailed JSON still includes them, and error messages may include paths. For a public summary, supply a separate `--markdown` path. Share private artifacts only with an agent authorized to read them.

With just a [GitHub Action summary](github-actions-xcode.md#interpret-the-result), the agent can explain counts and the verdict. Identifying specific tests requires more evidence. If you request a fix, ask for a fresh plan and a complete rerun to validate the change.
