# Shardproof for pytest

`pytest-shardproof` provides the Shardproof command and pytest plugin. It catches missing and duplicate tests across independent pytest jobs. Two green jobs with 50 passes each can still cover just 99 of the 100 tests you planned.

After installation, run a self-contained example in a temporary directory.

```console
$ shardproof demo
```

The example runs real tests and deliberately overlaps the two groups. It shows which test ran twice and which one never ran. The demo exits successfully when it catches the expected mistake.

## Use it in your suite

With the optional `parallel` extra installed, try a suite with at least two tests.

```bash
shardproof collect --shards 2 --output plan.json
pytest --splits 2 --group 1 --shardproof-manifest plan.json --shardproof-output first.json
pytest --splits 2 --group 2 --shardproof-manifest plan.json --shardproof-output second.json
shardproof verify --manifest plan.json --reports first.json second.json --strict
```

For manual splits, pass `--shardproof-shard 1` or `--shardproof-shard 2` alongside your own test selection instead of the pytest-split options.

Use the same plan, checkout, Python environment and CI attempt for all jobs. Keep the pytest exit status of every job. Verification only checks distribution. A skipped or failed attempt is accounted for. A missing report makes verification incomplete.

An incomplete run exits with 2. A mismatch exits with 1 in strict mode and warns otherwise. Use `--summary-only` to hide test IDs in verification logs. Keep raw JSON private if your parameters include sensitive data.

Alpha software. Python 3.11+ and pytest 8.2 to 9.x. MIT licensed.
