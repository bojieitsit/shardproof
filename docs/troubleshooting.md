# Troubleshooting

## Collection fails with ModuleNotFoundError

Use matching entry points. If your suite needs the project root on the import path, run both commands from that root.

```bash
python -m pytest_shardproof collect --shards 2 --output plan.json
python -m pytest --splits 2 --group 1 --shardproof-manifest plan.json --shardproof-output first.json
```

If your suite uses a src layout, install your project in the test environment first. Run `python -m pytest --collect-only` with the same shared selectors to inspect what pytest sees.

## Pytest selects extra files when the plan lives outside the project

Compare the `rootdir` and `testpaths` lines in the collection and test logs. On pytest 9.1.1 and 9.2.0, passing an existing external manifest path as a separate argument could move the root directory up a level. In a project configured with `testpaths = tests`, that also picked up a test under `docs/` and changed the IDs of the original tests.

Run each command from the project root. Keep artifacts inside the checkout or attach external paths to their flags with `=`. For example, with `ARTIFACTS` set to a fresh directory outside your checkout, collect the full plan and record the first of two jobs like this.

```bash
shardproof collect --shards 2 --output "$ARTIFACTS/plan.json"
python -m pytest --splits 2 --group 1 \
  --shardproof-manifest="$ARTIFACTS/plan.json" \
  --shardproof-output="$ARTIFACTS/first.json"
```

Give the second job the same plan and its own output path. Keep the same working directory and selection settings in both jobs.

## Pytest does not recognize --shardproof-output

Check `python -m pip show pytest-shardproof` in the interpreter that launches the tests. With plugin autoload disabled, add `-p shardproof` to the recording commands. Also load your splitter and workers explicitly if needed.

```bash
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest \
  -p shardproof -p pytest-split -p xdist -n 2 --splits 2 --group 1 \
  --shardproof-manifest plan.json --shardproof-output first.json
```

## Collection complains about --splits

Check your project's pytest addopts and the PYTEST_ADDOPTS environment variable. Move the split and group flags to the individual recording jobs. Keep shared flags such as marker selections in every step. A plan for a single group cannot stand in for the whole suite.

## The distribution is incomplete

1. Confirm that each job received the exact same plan file. Recollecting separately creates different run IDs.
2. Check for one distinct report per shard. Inspect the original job for a worker crash, an empty selection or an early stop from `-x`.
3. Compare commit, Python patch version, platform and pytest version. Keep environment matrices separate.
4. Use new output paths or a fresh directory. On GitHub Actions, rerun the full workflow after an attempt change.

An incomplete run returns 2 even in warning mode. Fix missing evidence before interpreting counts.

Look for early exits in fixtures and collection hooks. A call to `pytest.exit()` can stop a job even with a zero exit code. Check the original logs and rerun the complete set of jobs when a dependency becomes available again.

## Test IDs end in an xdist group name

With `--dist=loadgroup`, older versions of pytest-xdist append a scheduling group such as `@db` to the worker's test IDs. This can cause a false mismatch on Shardproof 0.1.0a4. Upgrade Shardproof to 0.1.0b1 or later in every job. If you need to stay on the alpha, upgrade to [pytest-xdist 3.9 or later](https://pytest-xdist.readthedocs.io/en/stable/changelog.html#pytest-xdist-3-9-0-2026-12-08). Collect a fresh plan and rerun all jobs. Avoid trimming IDs in saved reports, as parameter values can also contain `@`.

## Unexpected test phase with pytest 9 subtests

Version 0.1.0a2 can return `INCOMPLETE` when `unittest.TestCase.subTest` or the pytest `subtests` fixture emits extra call reports. Starting with 0.1.0a3, Shardproof counts one attempt per collected parent ID. A failed subtest contributes to the parent outcome. Individual subtests have no separate entry in the plan. After upgrading the recorder, collect a fresh plan and rerun every shard.

## All jobs pass but some IDs differ

Inspect the local JSON with `--json result.json`. Look for unstable parametrization IDs, different marker filters, generated test files or overlapping directory selectors. Compare `missing`, `unexpected`, `duplicates` and `repeats`. A repeat belongs to one shard. A duplicate crosses shard boundaries.

With pytest-split, check that each job receives the same ordered list of paths, random seed and duration file. In [pytest-split 0.11.0](https://github.com/jerry-git/pytest-split/blob/0.11.0/src/pytest_split/algorithms.py#L63-L70), `least_duration` can assign tests with the same short name and duration to different groups when collection order changes. See [pytest-split #109](https://github.com/jerry-git/pytest-split/pull/109). Rerun all groups with identical inputs and compare the IDs again.

## A file already exists

Use separate paths for the plan, every report, the JSON result and the Markdown summary. Shardproof refuses unrelated output files and symbolic links. A new invocation can replace previous Shardproof outputs. Preserve any historical evidence in a separate directory.
