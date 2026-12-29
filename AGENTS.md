# Working on Shardproof

These are contributor instructions. For an audit of another project's CI, use the [Shardproof skill](.agents/skills/shardproof/SKILL.md) and [agent guide](docs/agents.md).

## Find the change

- `src/pytest_shardproof/cli.py` collects pytest IDs. `plugin.py` records attempts on the controller, including local xdist events. `artifacts.py` binds reports to a manifest and run context.
- `xcode.py` reads flat and hierarchical enumerations, exported JSON and result bundles. The distribution checks use `verify.summarize`, `render.py` and `output.py`. Check all runners after a shared change.
- `xcode_plan.py` compares explicit method selections in two Xcode test plan files. Keep `shardproof.xcode.plan.v1` separate from distribution results. Preserve unknown counts on incomplete comparisons. Test both the CLI and the composite action.
- `junit.py` checks overlap between JUnit XML files using `verify.overlaps`. Preserve the `shardproof.junit.v1` format and unknown missing count for XML alone. In `shardproof.junit.count.v1`, report the unique count minus the expected count only on complete inputs. Keep missing and unexpected IDs unknown. With a pytest plan, `junit_plan.py` maps full node IDs to XML pairs. Keep `shardproof.junit.pytest.v1` separate and missing tests unknown for incomplete comparisons. Cover JUnit changes in `tests/test_junit.py`.
- `junit_capture.py` records compact plans and XML sidecars through pytest. `junit_groups.py` pairs inputs by context for `shardproof.junit.groups.v1` without importing pytest. Keep filters out of public summaries and test both capture and offline checks.
- `playwright_report.py` reads native Playwright Test JSON and validates retries. `playwright.py` checks execution reports. `playwright_selection.py` compares scheduled jobs' lists before execution. Keep `shardproof.playwright.selection.v1` separate from distribution results. Keep the two-browser example sanitized and check both the CLI and the action.
- `diff.py` compares reported IDs and skip transitions between runs. Keep `shardproof.diff.v1` separate from single-run distribution checks. Test all runners in `tests/test_diff.py` and `tests/test_playwright.py`.
- `scripts/build_standalone.py` lists shared modules for the Xcode, JUnit, Playwright and diff checkers. Keep all four import graphs compatible with Python 3.9 and the standard library alone. The pytest package requires Python 3.11+.
- `action.yml` runs `src/pytest_shardproof/action.py`. Check the input modes, output counts and log privacy in `tests/test_action.py`. The [Marketplace action](https://github.com/bojieitsit/shardproof-action) is a separate distribution. The demo workflow pins a published commit, so it cannot validate an uncommitted change.

## Preserve the contract

- Compare complete test IDs. Test outcomes and distribution are independent. Failed and skipped attempts still count. Keep the original test job exit codes visible.
- An incomplete or incompatible run cannot establish which tests are missing. Preserve exit 2 and the unknown count. Mismatches warn by default and return 1 with `--strict`.
- Keep raw IDs out of Markdown summaries. Use synthetic fixtures or sanitized exports. Keep private plans, bundles and detailed JSON out of Git.
- For behavior changes, reproduce the case in `tests/test_verification.py`, `tests/test_integration.py` or `tests/test_xcode.py` before fixing it. Check the user-facing result and exit code. Keep code, documentation and commit messages in English.

## Verify locally

Use the development environment from [CONTRIBUTING.md](CONTRIBUTING.md). Run from the repository root.

```bash
python -m pytest -q
ruff check .
ruff format --check .
```

For recording changes, exercise both independent pytest jobs and local workers with `shardproof demo --all --xdist`. For Xcode or shared logic, check both recorded examples.

```bash
python3 -IS scripts/check_xcode.py --replay
python3 -IS scripts/check_xcode.py --ui --replay
```

Each replay expects a clean split and a deliberate mismatch. It checks recorded reports. Describe a live simulator run only if you ran one. See the [unit](examples/ios/README.md) and [UI](examples/ios-ui/README.md) examples for live checks.
