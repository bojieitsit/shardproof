# Contributing to Shardproof

Useful contributions include small reproductions of surprising pytest behavior, compatibility fixes and examples from CI systems.

## Set up a checkout

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
python -m pytest -q
ruff check .
ruff format --check .
shardproof demo --all --xdist
```

## Change behavior

Start with a failing test. Use a small fixture for distribution logic and a subprocess test for anything involving pytest hooks, command-line options or worker processes. Keep the original pytest result visible. If a report is incomplete, the verifier must avoid claiming that its tests were missing.

Use English for code, commits, issues and documentation. Explain the problem, the change in behavior and how you tested it in your pull request.

## Report a problem

Share the smallest synthetic suite and commands that reproduce the issue. Include operating system, Python, pytest, splitter and worker versions, plus the observed exit codes. Remove private names, paths, tokens and test parameters. Avoid posting raw reports from private projects.
