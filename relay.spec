# Standalone, console-based rendezvous relay for Windows and Linux.
from PyInstaller.utils.hooks import collect_all, collect_submodules

packages = [
    "fastapi",
    "uvicorn",
    "starlette",
    "pydantic",
    "websockets",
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
    ["run_relay.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # The relay never touches media or input, so leave those large libraries out.
    excludes=[
        "tkinter", "aiortc", "av", "numpy", "PIL", "mss", "soundcard", "imageio_ffmpeg",
        "pyautogui", "Xlib", "pyperclip",
    ],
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
    name="Lumen-Relay",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
)
