from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
MODULES = ("__init__", "artifacts", "output", "render", "verify", "xcode")
ENTRY_POINT = b"from pytest_shardproof.xcode import main\n\nraise SystemExit(main())\n"


def build(output: Path) -> None:
    files = {"__main__.py": ENTRY_POINT, "LICENSE": (ROOT / "LICENSE").read_bytes()}
    sample = "pytest_shardproof/snapkit.json"
    files[sample] = (ROOT / "src" / sample).read_bytes()
    for module in MODULES:
        name = f"pytest_shardproof/{module}.py"
        files[name] = (ROOT / "src" / name).read_bytes()
    output.parent.mkdir(exist_ok=True, parents=True)
    with ZipFile(output, "w") as archive:
        for name, data in files.items():
            archive.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED)


if __name__ == "__main__":
    build(Path("dist/shardproof-xcode.pyz"))
