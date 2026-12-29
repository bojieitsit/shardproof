from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
MODULES = ("__init__", "artifacts", "output", "render", "verify")


def build(output: Path, runner: str) -> None:
    entry = f"from pytest_shardproof.{runner} import main\n\nraise SystemExit(main())\n"
    files = {"__main__.py": entry.encode(), "LICENSE": (ROOT / "LICENSE").read_bytes()}
    if runner == "xcode":
        sample = "pytest_shardproof/snapkit.json"
        files[sample] = (ROOT / "src" / sample).read_bytes()
    modules = (*MODULES, runner)
    if runner == "xcode":
        modules += ("xcode_plan",)
    if runner in ("junit", "diff"):
        modules += ("junit_plan", "junit_groups")
    if runner in ("playwright", "diff"):
        modules += ("playwright_report", "playwright_selection")
    if runner == "diff":
        modules += ("playwright",)
        modules += ("junit", "xcode", "xcode_plan")
    for module in modules:
        name = f"pytest_shardproof/{module}.py"
        files[name] = (ROOT / "src" / name).read_bytes()
    if (
        output.parent.is_symlink()
        or output.is_symlink()
        or (output.exists() and output.stat().st_nlink > 1)
    ):
        raise SystemExit(f"Refusing to overwrite a linked path: {output}")
    output.parent.mkdir(exist_ok=True, parents=True)
    with ZipFile(output, "w") as archive:
        for name, data in files.items():
            archive.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED)
