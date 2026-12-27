from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

src = Path(SPECPATH).resolve().parents[1] / "src"
stedra = src / "stedra"
datas = [
    (str(stedra / "assets"), "stedra/assets"),
    (str(stedra / "workflows/builtins"), "stedra/workflows/builtins"),
    *[
        (str(path), "stedra/core/migrations/sqlite")
        for path in (stedra / "core/migrations/sqlite").glob("*.sql")
    ],
    (str(stedra / "__init__.py"), "stedra"),
    *[
        (str(stedra / "runner" / name), "stedra/runner")
        for name in ("__init__.py", "test_report_runtime.py", "test_report_wrapper.py")
    ],
]

a = Analysis(
    [str(stedra / "cli/app.py")],
    pathex=[str(src)],
    datas=datas,
    hiddenimports=collect_submodules("uvicorn"),
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, exclude_binaries=True, name="sted", console=True, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="sted", upx=False)
