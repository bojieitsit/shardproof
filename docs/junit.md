# Check test distribution across JUnit XML reports

To compare a pull request with a previous run, use [`shardproof diff junit`](diff.md). The checks below use reports from a single run.

If each CI job already writes a JUnit XML file, Shardproof can find tests recorded by more than one job. You can also [check a known total](#check-an-expected-count) or add an [independent pytest collection](#check-a-pytest-collection) to identify missing tests. All three checks run offline and require no Shardproof plugin in the test jobs.

For a pytest matrix, you can optionally [record a count plan and group reports](#group-pytest-reports) with the pytest plugin.

## Check your reports

With Python 3.9 or later, download [shardproof-junit.pyz](https://github.com/bojieitsit/shardproof/releases/download/v0.1.0b13/shardproof-junit.pyz) and [SHA256SUMS](https://github.com/bojieitsit/shardproof/releases/download/v0.1.0b13/SHA256SUMS) into the same directory. Check the archive and run it against the XML files from two jobs.

```bash
grep '  shardproof-junit.pyz$' SHA256SUMS | shasum -a 256 -c -
python3 -IS shardproof-junit.pyz --reports first.xml second.xml --shards 2
```

If you prefer the Python package, use a Python 3.11+ virtual environment. The package includes a pytest plugin. Only the job that compares the files needs the package.

```bash
python -m pip install pytest-shardproof==0.1.0b13
shardproof junit --reports first.xml second.xml --shards 2
```

## Try two reports

From the repository root, build and run the standalone checker with Python 3.9+ and the standard library.

```bash
python3 -IS scripts/build_junit.py
python3 -IS dist/shardproof-junit.pyz \
  --reports examples/junit/first.xml examples/junit/second.xml --strict
```

Both jobs report two passes. The [first](../examples/junit/first.xml) covers USD and EUR. The [second](../examples/junit/second.xml) covers EUR and GBP. Expect **four records, three unique IDs and one overlap**. Both jobs ran `test_total[EUR]` in `checkout.PaymentTests`, so strict mode exits with code 1.

To simulate a corrected split, give the second job JPY in place of EUR in a copy of the example.

```bash
mkdir -p .shardproof
sed 's/EUR/JPY/' examples/junit/second.xml > .shardproof/second-fixed.xml
python3 -IS dist/shardproof-junit.pyz \
  --reports examples/junit/first.xml .shardproof/second-fixed.xml --strict
```

Expect four unique IDs and exit code 0. For a real overlap, correct the job selectors and compare fresh reports. JUnit reports alone cannot tell you which IDs were expected.

## Check an expected count

Starting in beta 12, use an independently known total when a separate collection job would need the full project's dependencies. For example, suppose a verified run of the same suite had **155 distinct IDs** and you expect the same selection today. Download one XML file from each of the two planned jobs and run this in the final step.

```bash
python3 -IS shardproof-junit.pyz --reports first.xml second.xml --shards 2 --expected-count 155
```

With the Python package, use `shardproof junit` in place of `python3 -IS shardproof-junit.pyz`. Add `--strict` to fail on a mismatch. Set `--shards` from the planned job count. The expected count must be a positive integer. Choose just one of `--expected-count`, `--pytest-collection` and `--manifest`.

Shardproof counts distinct `(classname, name)` pairs across all the reports. For example, 78 and 76 disjoint IDs yield 154 unique IDs and a difference of −1. A total above 155 also triggers a mismatch. A pair that appears in two jobs still triggers a mismatch even when the total matches.

Use a trusted total for the same suite and review it when tests change. Summing the current reports' counters can hide an omission. Compare shards from the same commit, Python and pytest versions, marker expression and `-k` filter. XML cannot verify these settings. Run a separate check for each environment.

**A matching count cannot prove the right tests ran.** If one ID replaces another, the total can stay the same. To name the missing test, supply its expected ID as part of a full plan. See the [SymPy replay](sympy.md#check-the-count-without-a-collection).

## Group pytest reports

Beta 13 can check one expected count per environment and selection. A collection writes a small plan without test IDs. Each test job writes a JSON file beside its own XML report. The jobs do not need to download the plan.

### Try two shards

Run these commands from a Git checkout with the project's test dependencies installed in a Python 3.11+ virtual environment. Replace `tests/` with your test path. Use the same test paths, filters and pytest settings for collection and both shards.

```bash
python -m pip install "pytest-shardproof[parallel]==0.1.0b13"
python -m pytest tests/ --collect-only -qq --shardproof-count-plan=plan.json
python -m pytest tests/ --splits 2 --group 1 --junitxml=1.xml --shardproof-sidecar
python -m pytest tests/ --splits 2 --group 2 --junitxml=2.xml --shardproof-sidecar
shardproof junit --count-plans plan.json --shards 2 --reports 1.xml 2.xml --summary-only
```

In CI, keep the existing test jobs required. Run the unsplit collection once per selection, for example in the first job before splitting. Add `--shardproof-sidecar` to each existing pytest command that writes XML. With pytest-split the plugin reads `--group` and `--splits`. For manual splits, set `--shardproof-shard N` to the one-based job number.

Upload `plan.json`, `1.xml`, `1.xml.json`, `2.xml` and `2.xml.json` as private artifacts. Keep each XML file next to its JSON file. Use a fresh directory per run. In the final job you can use the [standalone checker](#check-your-reports) with Python 3.9+ and no project dependencies.

```bash
python3 -IS shardproof-junit.pyz --count-plans plan.json --shards 2 \
  --reports 1.xml 2.xml --summary-only --markdown summary.md
```

For an advisory trial, set `continue-on-error: true` **only on the final verification job**. Mismatches warn by default. Incomplete inputs still return 2. The [manual GitHub Actions example](../.github/workflows/junit-pilot.yml) uses `--strict` in that advisory job so a mismatch appears in the job log. It installs this repository from source and builds its own checker. In your project, install the package above and use the release archive instead.

### Multiple environments or filters

Store one plan and all its XML/JSON pairs in each directory, for example `reports/py311/` and `reports/py314/`. The final job can check both directories together.

```bash
shardproof junit --count-plans 'reports/*/plan.json' --shards 2 \
  --reports 'reports/*/*.xml' --summary-only --json detail.json --markdown summary.md
```

Each plan must have a distinct context. Shardproof matches the Git revision (falling back to `GITHUB_SHA`), Python implementation and version, pytest version, OS and architecture, exact `-m` and `-k` expressions, and GitHub run ID and attempt when present. The same test can appear once in each group. Each group needs exactly one report for each shard from 1 through `--shards`.

The checker verifies each XML file against the SHA-256 digest in its sidecar. Unmatched reports, stale pairs, duplicate plans and missing shards make the overall result `INCOMPLETE`. The terminal names differing fields without printing their values. Keep the metadata private because it contains filter expressions.

This comparison cannot detect a whole group if neither its plan nor its reports arrive. Keep positional test paths, dependencies and other selection settings consistent. Run separate checks for different suites that share the same context or use different numbers of shards. An equal count can hide a substituted test. Use a [full collection](#check-a-pytest-collection) to identify missing IDs.

## Check a pytest collection

This option requires Shardproof 0.1.0b5 or later. Run the example from the repository root with the [downloaded checker](#check-your-reports) in `dist/` or build it there with `python3 -IS scripts/build_junit.py`.

Compare the two original XML files with the [four expected IDs](../examples/junit/collected.txt).

```bash
python3 -IS dist/shardproof-junit.pyz \
  --pytest-collection examples/junit/collected.txt --shards 2 \
  --reports examples/junit/first.xml examples/junit/second.xml --strict
```

The four records hide a missing `checkout.py::PaymentTests::test_total[JPY]` and a duplicate EUR case. Expect exit code 1. Substitute `.shardproof/second-fixed.xml` for the second file to see all four IDs accounted for and exit code 0.

In CI, collect the full suite once with the same pytest root, environment and selection as the test jobs, with splitting disabled. Require a successful collection and save the complete UTF-8 output. The checker expects one node ID per line and the final pytest count. If plugins add extra output, use a manifest instead.

```bash
python -m pytest --collect-only -q --color=no --disable-warnings > collected.txt
```

Each test job can keep its usual `--junitxml` output. Gather the collection and XML files in a final job. Set `--shards` to the planned job count.

```bash
python3 -IS dist/shardproof-junit.pyz --pytest-collection collected.txt \
  --shards 2 --reports first.xml second.xml --strict
```

If you already have a `plan.json` from [`shardproof collect`](../README.md#check-a-suite), use `--manifest plan.json` in place of `--pytest-collection collected.txt --shards 2`. The manifest supplies both the test IDs and the job count. Check it in the same revision and CI attempt.

Use standard Python tests in `.py` files and pytest's default JUnit names. For example, `tests/cart.py::TestCart::test_total[JPY]` maps to `classname="tests.cart.TestCart"` and `name="test_total[JPY]"`. Custom prefixes and rewritten names can invalidate this mapping. Verify the source of each XML file separately because the reports carry no binding to the collection.

## Check a CI run

Collect one distinct, nonempty XML file per shard from the same commit, run attempt and environment. Check different OS or runtime versions separately if each version should run the same suite. Keep the original test job exit codes visible.

For four shards, run this after downloading their reports.

```bash
python3 -IS dist/shardproof-junit.pyz --reports 'reports/shard-*.xml' \
  --shards 4 --strict --summary-only --markdown summary.md --json detail.json
```

The Python package accepts the same options after `shardproof junit`.

Supply at least two files. You can repeat `--reports` and mix paths with quoted glob patterns, including `'reports/**/*.xml'` for nested directories. Set `--shards` to the expected job count so a missing file cannot silently shrink the comparison.

## Read the result

Shardproof compares the exact `(classname, name)` pair for each `testcase`, including parameter values. Check that the pair uniquely identifies a test across the suite. Two planned IDs that map to the same pair make the plan ambiguous. Without a plan they can look like an overlap. Both attributes are required. The name must be nonblank. The overlap check accepts an explicit `classname=""`, as in pytest reports for skipped modules.

The checker reads `testcase` children of `testsuite`, including nested suites under `testsuite` or `testsuites`. Failed and skipped cases count as records. Repeats confined to one file are informational. Log text and properties are ignored. Reports with a DOCTYPE are rejected.

A suite's `tests` counter may include subtests without individual XML rows. If the count differs from the row count, the overlap check warns and compares the available IDs. Checking an expected total or a pytest plan returns `INCOMPLETE`.

| Result | Default exit | With `--strict` | Meaning |
| --- | ---: | ---: | --- |
| PASSED | 0 | 0 | No cross-report overlap. The supplied total or plan matches, if present. |
| MISMATCH | 0 | 1 | Cross-report overlap, a different unique count than expected or a missing or unexpected ID in a plan comparison. |
| INCOMPLETE | 2 | 2 | Missing or invalid inputs. A plan also requires unambiguous IDs, consistent file counters and at least one planned ID in each report. |

Use `--summary-only` to hide test IDs in the terminal. Publish the counts-only Markdown. Keep the plan, XML and detailed JSON private. The numbers in `duplicates` and `repeats` index the corresponding `reports` paths starting at 1.

- **XML only** (`shardproof.junit.v1`). The fields `expected`, `missing` and `unexpected` are always `null`.
- **XML with a known total** (`shardproof.junit.count.v1`). `expected` holds the supplied count. `count_delta` is `unique - expected`, or `null` for an incomplete check. Both `missing` and `unexpected` remain `null`.
- **XML with count plans and sidecars** (`shardproof.junit.groups.v1`). Read the overall `status` and `errors`, then each count result in `groups`. Each group includes its `plan` path and one-based `report_shards` aligned with `reports`. An incomplete group has no count delta. The plan and sidecar formats are `shardproof.junit.plan.v1` and `shardproof.junit.sidecar.v1`.
- **XML with a pytest plan** (`shardproof.junit.pytest.v1`). `expected` counts planned tests. `missing` lists full pytest node IDs. Like `duplicates`, each entry in `unexpected` includes `classname`, `name` and `shards`. An incomplete check leaves `missing` and `unexpected` as `null`. Inspect `errors` and `warnings` before drawing conclusions.
