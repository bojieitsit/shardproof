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

## Preview the website

The [playground](https://bojieitsit.github.io/shardproof/) uses synthetic examples. The build runs Shardproof's distribution check for each scenario and writes the results to `dist/site/scenarios.json`.

Run these commands from the repository root with Python 3.11 or later. Open [localhost:8000](http://localhost:8000/) and rebuild after editing `website/`.

```bash
python3 -IS scripts/build_site.py
python3 -m http.server 8000 --bind 127.0.0.1 --directory dist/site
```

## Report a problem

Share the smallest synthetic suite and commands that reproduce the issue. Include operating system, Python, pytest, splitter and worker versions, plus the observed exit codes. Remove private names, paths, tokens and test parameters. Avoid posting raw reports from private projects.
