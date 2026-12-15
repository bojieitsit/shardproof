import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    (tmp_path / "scripts").mkdir()
    shutil.copy(ROOT / "scripts/build_site.py", tmp_path / "scripts")
    shutil.copytree(
        ROOT / "src", tmp_path / "src", ignore=shutil.ignore_patterns("__pycache__")
    )
    shutil.copytree(ROOT / "docs/brand", tmp_path / "docs/brand")
    (tmp_path / "website/assets").mkdir(parents=True)
    (tmp_path / "website/index.html").write_text("<main>Demo</main>", encoding="utf-8")
    (tmp_path / "website/assets/style.css").write_text("main {}", encoding="utf-8")
    return tmp_path


def build(checkout: Path) -> Path:
    subprocess.run(
        [sys.executable, "-IS", "scripts/build_site.py"],
        cwd=checkout,
        check=True,
        timeout=30,
    )
    return checkout / "dist/site"


def test_site_scenarios(checkout: Path) -> None:
    site = build(checkout)
    data = json.loads((site / "scenarios.json").read_text(encoding="utf-8"))
    clean = {
        "status": "passed",
        "expected": 16,
        "recorded": 16,
        "unique": 16,
        "shards": 2,
        "received": 2,
        "missing": [],
        "duplicates": {},
        "repeats": {},
        "unexpected": [],
        "outcomes": {"passed": 16},
        "errors": [],
    }
    assert data.pop("clean") == clean
    assert data.pop("missing") == {
        **clean,
        "status": "incomplete",
        "recorded": 8,
        "unique": 8,
        "received": 1,
        "outcomes": {"passed": 8},
        "errors": ["Missing shard reports: 2"],
    }
    for number in range(1, 9):
        test = f"{number:02d}"
        assert data.pop(test) == {
            **clean,
            "status": "mismatch",
            "unique": 15,
            "missing": ["16"],
            "duplicates": {test: [1, 2]},
        }
    assert not data


def test_site_build_is_isolated_and_repeatable(checkout: Path) -> None:
    release = checkout / "dist/shardproof-xcode.pyz"
    release.parent.mkdir()
    release.write_bytes(b"release")
    site = build(checkout)
    first = (site / "scenarios.json").read_bytes()
    build(checkout)
    assert (site / "scenarios.json").read_bytes() == first
    assert release.read_bytes() == b"release"
    files = {
        "index.html": "website/index.html",
        "assets/style.css": "website/assets/style.css",
        "mark.svg": "docs/brand/mark.svg",
        "social-preview.png": "docs/brand/social-preview.png",
    }
    assert {p.relative_to(site).as_posix() for p in site.rglob("*") if p.is_file()} == {
        *files,
        "scenarios.json",
    }
    for name, source in files.items():
        assert (site / name).read_bytes() == (checkout / source).read_bytes()


def test_site_does_not_follow_output_links(checkout: Path) -> None:
    private = checkout / "private"
    private.mkdir()
    try:
        (checkout / "dist").symlink_to(private, target_is_directory=True)
    except OSError:
        pytest.skip("Directory symlinks are unavailable")
    with pytest.raises(subprocess.CalledProcessError):
        build(checkout)
    assert not list(private.iterdir())


def test_rebuild_preserves_files_linked_outside_the_site(checkout: Path) -> None:
    site = build(checkout)
    original = checkout / "original.html"
    original.write_text("original", encoding="utf-8")
    (site / "index.html").unlink()
    (site / "index.html").hardlink_to(original)
    with pytest.raises(subprocess.CalledProcessError):
        build(checkout)
    assert original.read_text(encoding="utf-8") == "original"
