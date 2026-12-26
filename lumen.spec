# Build on the target OS (Windows or Linux); PyInstaller is not cross-compiler.
from PyInstaller.utils.hooks import collect_all, collect_submodules

packages = [
    "aiortc",
    "av",
    "mss",
    "pyautogui",
    "fastapi",
    "uvicorn",
    "starlette",
    "pydantic",
    "websockets",
    "aioice",
    "cryptography",
]

datas = [("lumen/static", "lumen/static")]
binaries = []
hiddenimports = []
for package in packages:
    package_datas, package_bins, package_hidden = collect_all(package)
    datas += package_datas
    binaries += package_bins
    hiddenimports += package_hidden
    hiddenimports += collect_submodules(package)

analysis = Analysis(
    ["run_host.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter"],
    noarchive=False,
    optimize=1,
)
pyz = PYZ(analysis.pure)
exe = EXE(
    pyz,
    analysis.scripts,
    analysis.binaries,
    analysis.datas,
    [],
    name="Lumen",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
)
