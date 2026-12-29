# Check pytest jobs

When multiple CI jobs run separate parts of a suite, Shardproof compares every test ID in an independent collection against the attempts in all jobs. Keep your existing splitter. For a single invocation such as `pytest -n auto`, [compare two runs](diff.md) instead.

If each job already writes JUnit XML, you can [check a known total](junit.md#check-an-expected-count) without a collection job or [compare the reports with a pytest collection](junit.md#check-a-pytest-collection) to identify missing IDs. Neither option requires a recording plugin.

To compare a matrix of Python versions or filters, [capture a count plan and JSON sidecars](junit.md#group-pytest-reports) with the pytest plugin. The final job can check all groups offline.

[Try the demo](#try-the-demo) · [Check a suite](#check-a-suite) · [GitHub Actions](#github-actions) · [Limits](#pytest-limits) · [DESC](#desc-example) · [SymPy](#sympy-example)

## Try the demo

![Shardproof finds 99 unique tests in 100 passes. Checkout case 100 is missing and case 50 ran in both shards.](demo.gif)

The pytest integration supports Python 3.11+ and pytest 8.2–9.x. Create a virtual environment and install the beta from PyPI.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install pytest-shardproof==0.1.0b13
shardproof demo
```

On Windows PowerShell, create the environment with `py -m venv .venv` and activate it with `.\.venv\Scripts\Activate.ps1`.

The demo runs a small checkout suite in a temporary directory. It deliberately overlaps two groups and checks the exact missing and duplicate IDs. You should see `MISMATCH`. The inner verification returns 1 and the demo returns 0 when it reproduces the problem.

To also try a clean split and a missing report with two local workers per job, install the `parallel` extra.

```bash
python -m pip install "pytest-shardproof[parallel]==0.1.0b13"
shardproof demo --all --xdist
```

## Check a suite

Run the following commands from your project's root in the environment that runs your tests. The example uses pytest-split, included in the `parallel` extra.

```bash
python -m pip install "pytest-shardproof[parallel]==0.1.0b13"
```

To install from source, run `python -m pip install ".[parallel]"` from the Shardproof repository root, then return to your project. The plugin stays idle until you pass recording options.

### 1. Collect the plan

```bash
shardproof collect --shards 2 --output .shardproof/plan.json
```

Collect once per run in the same checkout and environment as the test jobs. Pass shared selectors after `--`, for example `-- tests/unit -m "not slow"`. Apply those selectors to each job. Leave shard-specific selection out of the plan.

If you usually run `python -m pytest`, use `python -m pytest_shardproof collect` so both commands can import modules from your working directory.

### 2. Record each shard

Give each job a copy of the **same plan** and its own output path. Try both commands locally with a suite of at least two tests.

```bash
pytest --splits 2 --group 1 \
  --shardproof-manifest .shardproof/plan.json \
  --shardproof-output .shardproof/shard-1.json

pytest --splits 2 --group 2 \
  --shardproof-manifest .shardproof/plan.json \
  --shardproof-output .shardproof/shard-2.json
```

Shardproof reads the one-based shard number from pytest-split. For manual splits, replace `--splits 2 --group 1` with `--shardproof-shard 1` and your own selection. If your jobs already use local pytest-xdist workers, keep your usual `-n` setting. The controller records setup, call and teardown events.

### 3. Verify the reports

```bash
shardproof verify \
  --manifest .shardproof/plan.json \
  --reports '.shardproof/shard-*.json' \
  --json .shardproof/result.json \
  --markdown .shardproof/summary.md \
  --strict
```

| Distribution | Default exit | Strict exit | Meaning |
| --- | ---: | ---: | --- |
| PASSED | 0 | 0 | Every planned ID has one accounted-for attempt. |
| MISMATCH | 0 | 1 | Complete evidence shows missing, unexpected or repeated IDs. |
| INCOMPLETE | 2 | 2 | A job is absent, interrupted or incompatible, or a report is invalid. |

Invalid arguments and unreadable manifests also return 2. A missing shard makes the number of missing tests unknown. Two reports for the same shard are an input error.

**Keep every original pytest job as a required check.** Distribution and pytest outcomes are independent. A recorded failure, skip, expected failure or setup error counts as an attempt. A setup error or skip can prevent a test body from running. Teardown errors are reported in addition to the primary outcome.

## GitHub Actions

The [manual workflow](../.github/workflows/shards.yml) checks this repository's tests across two independent jobs. It shares a plan through artifacts, uploads reports even after test failures and posts a counts-only job summary. Use **Re-run all jobs** to generate a fresh plan for each attempt.

When adapting the workflow, install your project's test dependencies and `"pytest-shardproof[parallel]==0.1.0b13"` in the plan and test jobs. The verify job only needs `pytest-shardproof==0.1.0b13`.

Start in warning mode by omitting `--strict`. Keep reports in a fresh directory per run. Use `--summary-only` to hide test IDs in verification logs. Restrict access to manifests, reports and detailed JSON. Node IDs may include sensitive parameter values. Markdown output contains no test IDs.

## Pytest limits

- Each plan covers one Python version, platform, pytest version, revision and CI attempt. Run verification separately for each environment in a matrix.
- A random run ID and a SHA-256 digest tie Shardproof JSON reports to a particular collection. Git HEAD is checked when available, with GITHUB_SHA as a fallback. JUnit XML lacks this binding. Dirty working trees, dependency changes and forged artifacts are outside this check.
- Collection imports project code and executes hooks. Use a trusted checkout. Collection adds work to CI and requires stable, unique IDs. Tests excluded from the plan and all jobs are invisible.
- Subtests count toward their parent test's outcome on pytest 9 and on pytest 8 with the optional `pytest-subtests` plugin. Shardproof checks the distribution of collected IDs, so it cannot detect missing iterations inside a test.
- Use one nonempty report per shard. Intentional overlap, automatic retries, distributed workers on different hosts and partial reruns are outside the supported scope. Repeated attempts within a shard are reported separately.

## DESC example

All [24 JAX compatibility jobs](https://github.com/PlasmaControl/DESC/actions/runs/38797937874) passed, but **one entire group never ran**. DESC split its unit tests into [three pytest groups](https://github.com/PlasmaControl/DESC/blob/1d5c1d55f14cc594043ba1b9ee69c44538058ef7/.github/workflows/jax_tests.yml#L64-L69). The matrix scheduled [only groups 1 and 2](https://github.com/PlasmaControl/DESC/blob/1d5c1d55f14cc594043ba1b9ee69c44538058ef7/.github/workflows/jax_tests.yml#L19-L38) for each of 12 JAX versions.

We compared public CI logs from the same checkout. Each JAX version recorded the same 582 test IDs. The [regular unit jobs](https://github.com/PlasmaControl/DESC/actions/runs/38797937468) recorded 873 distinct IDs across Python versions, including **291 absent from every JAX job**. DESC [merged our one-line fix](https://github.com/PlasmaControl/DESC/pull/2451) to schedule group 3 for each version, expanding the matrix from 24 to 36 jobs.

For a three-way split, set `--shards 3` when you [collect the plan](#1-collect-the-plan) for each version. If only two reports arrive, [verification](#3-verify-the-reports) returns `INCOMPLETE` (exit 2) and leaves the missing test count unknown.

## SymPy example

We ran two unchanged test files from SymPy 1.14.0 in two local pytest jobs. Then we reversed the file order in the second job. Both jobs still exited successfully, with the same totals across the two jobs.

| File order | Passed | Skipped | Xfailed | Unique test IDs |
| --- | ---: | ---: | ---: | ---: |
| Same in both jobs | 153 | 1 | 1 | 155 |
| Reversed in job 2 | 153 | 1 | 1 | **154** |

Two different tests share the name `test_issue_3449`. Shardproof showed which one ran twice and which one never ran.

```text
Missing:
  'sympy/core/tests/test_numbers.py::test_issue_3449'

Duplicate:
  'sympy/core/tests/test_power.py::test_issue_3449' (shards: 1, 2)
```

[Reproduce the experiment](sympy.md) with pytest-split 0.11.0 and `least_duration`. We introduced the order change locally and confirmed the result with JUnit XML.

[Troubleshooting](troubleshooting.md) · [Report a problem](https://github.com/bojieitsit/shardproof/issues/new/choose)
