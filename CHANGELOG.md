# Changelog

## 0.1.0a3

- Fix false `INCOMPLETE` results for pytest 9 subtests in serial and local xdist runs. Each collected parent counts once, and failed subtests contribute to its outcome.
- Add a [reproducible SymPy example](docs/sympy.md) showing how two successful jobs can miss a test while preserving the total.

## 0.1.0a2

- Use Shardproof as the project name and `pytest-shardproof` as the Python package name.
- Run an isolated example from an installed wheel with `shardproof demo`.
- Support `python -m pytest_shardproof` for suites that import modules from the project root.
- Guard output files against path aliases, directory changes during pytest execution and accidental overwrites.
- Reject stale report bundles from a different known Git revision.
- Exercise minimum supported plugin versions in CI.

## 0.1.0a1 · Local prototype

- Collect pytest IDs, record per-shard attempts and verify distribution across jobs.
- Support manual splits, pytest-split and local pytest-xdist workers.
- Report missing, unexpected and repeated IDs in the terminal and JSON, with a counts-only Markdown summary.
