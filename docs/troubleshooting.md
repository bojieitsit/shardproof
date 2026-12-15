# Troubleshooting

## Collection fails with ModuleNotFoundError

Use matching entry points. If your suite needs the project root on the import path, run both commands from that root.

```bash
python -m pytest_shardproof collect --shards 2 --output plan.json
python -m pytest --splits 2 --group 1 --shardproof-manifest plan.json --shardproof-output first.json
```

If your suite uses a src layout, install your project in the test environment first. Run `python -m pytest --collect-only` with the same shared selectors to inspect what pytest sees.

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

## All jobs pass but some IDs differ

Inspect the local JSON with `--json result.json`. Look for unstable parametrization IDs, different marker filters, generated test files or overlapping directory selectors. Compare `missing`, `unexpected`, `duplicates` and `repeats`. A repeat belongs to one shard. A duplicate crosses shard boundaries.

## A file already exists

Use separate paths for the plan, every report, the JSON result and the Markdown summary. Shardproof refuses unrelated output files and symbolic links. A new invocation can replace previous Shardproof outputs. Preserve any historical evidence in a separate directory.
