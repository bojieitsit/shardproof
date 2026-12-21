import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from build_standalone import build

    build(Path("dist/shardproof-playwright.pyz"), "playwright")
