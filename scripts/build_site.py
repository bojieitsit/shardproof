import json
import shutil
import sys
from collections import Counter, defaultdict
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLAN = [f"{number:02d}" for number in range(1, 17)]
sys.path.insert(0, str(ROOT / "src"))


def scenario(*jobs: list[str]) -> dict:
    from pytest_shardproof.verify import summarize

    hits = defaultdict(list)
    for shard, tests in enumerate(jobs, 1):
        for test in tests:
            hits[test].append(shard)
    seen = set(range(1, len(jobs) + 1))
    outcomes = Counter(passed=sum(map(len, jobs)))
    return asdict(summarize(PLAN, 2, seen, hits, outcomes, []))


def scenarios() -> dict:
    first, second = PLAN[:8], PLAN[8:]
    results = {"clean": scenario(first, second), "missing": scenario(first)}
    for test in first:
        results[test] = scenario(first, [*second[:-1], test])
    return results


def build() -> None:
    source = ROOT / "website"
    output = ROOT / "dist/site"
    if not (source / "index.html").is_file():
        raise SystemExit("Missing website/index.html")
    if output.parent.is_symlink() or output.is_symlink():
        raise SystemExit("Site output must be a local directory")
    if source.is_symlink() or any(p.is_symlink() for p in source.rglob("*")):
        raise SystemExit("Unexpected symlink in website assets")
    for path in output.rglob("*"):
        if path.is_symlink() or (path.is_file() and path.stat().st_nlink > 1):
            raise SystemExit(f"Refusing to overwrite a linked path: {path}")
    shutil.copytree(source, output, dirs_exist_ok=True)
    for name in ("mark.svg", "social-preview.png"):
        shutil.copyfile(ROOT / "docs/brand" / name, output / name)
    (output / "scenarios.json").write_text(
        json.dumps(scenarios()) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    build()
