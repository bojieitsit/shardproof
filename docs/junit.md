# Find overlap across JUnit XML reports

If each CI job already writes a JUnit XML file, Shardproof can find tests recorded by more than one job. You can check existing reports offline without installing a pytest plugin or rerunning the suite.

## Check your reports

With Python 3.9 or later, download [shardproof-junit.pyz](https://github.com/bojieitsit/shardproof/releases/download/v0.1.0b4/shardproof-junit.pyz) and [SHA256SUMS](https://github.com/bojieitsit/shardproof/releases/download/v0.1.0b4/SHA256SUMS) into the same directory. Check the archive and run it against the XML files from two jobs.

```bash
grep '  shardproof-junit.pyz$' SHA256SUMS | shasum -a 256 -c -
python3 -IS shardproof-junit.pyz --reports first.xml second.xml --shards 2
```

If you prefer the Python package, use a Python 3.11+ virtual environment. The package includes a pytest plugin. Only the job that compares the files needs the package.

```bash
python -m pip install pytest-shardproof==0.1.0b4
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

Expect four unique IDs and exit code 0. For a real overlap, correct the job selectors and compare fresh reports. **Tests absent from every report remain invisible.** JUnit reports alone provide no independent list of expected tests.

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

Shardproof compares the exact `(classname, name)` pair for each `testcase`, including parameter values. Check that the pair uniquely identifies a test across the suite. If separate tests share a pair, they can look like an overlap. Both attributes are required. The name must be nonblank. An explicit `classname=""` is valid, as in pytest reports for skipped modules.

The checker reads `testcase` children of `testsuite`, including nested suites under `testsuite` or `testsuites`. Failed and skipped cases count as records. Repeats confined to one file are informational. Log text and properties are ignored. Reports with a DOCTYPE are rejected.

The checker compares the IDs written by the reporter. A suite's `tests` counter may include subtests without individual XML rows. If a counter differs from the row count, Shardproof warns and keeps comparing the available IDs. Inspect the original job before interpreting a count difference as a missing test.

| Overlap check | Default exit | With `--strict` | Meaning |
| --- | ---: | ---: | --- |
| PASSED | 0 | 0 | No ID appears in multiple files. |
| MISMATCH | 0 | 1 | At least one ID appears in multiple files. |
| INCOMPLETE | 2 | 2 | Reports are missing, invalid or unreadable. |

Use `--summary-only` to hide test IDs in the terminal. Publish the counts-only Markdown. Keep XML and detailed JSON private. The JSON format is `shardproof.junit.v1`. Numbers in `duplicates` and `repeats` index the `reports` paths starting at 1. `expected`, `missing` and `unexpected` are always `null`. If an input is invalid, counts include only the readable, valid reports. The `errors` and `warnings` lists explain the limitations.
