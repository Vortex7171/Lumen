# Build on the target OS. macOS wraps the onedir build in a .app bundle.
import sys

from PyInstaller.utils.hooks import collect_all, collect_submodules

datas = [("lumen/static", "lumen/static")]
binaries = []
hiddenimports = []
for package in ("PySide6", "shiboken6", "soundcard", "imageio_ffmpeg"):
    package_datas, package_bins, package_hidden = collect_all(package)
    datas += package_datas
    binaries += package_bins
    hiddenimports += package_hidden
    hiddenimports += collect_submodules(package)

hiddenimports += [
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebChannel",
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets.auto",
]

analysis = Analysis(
    ["run_desktop.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "notebook"],
    noarchive=False,
    optimize=1,
)
pyz = PYZ(analysis.pure)
exe = EXE(
    pyz,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="Lumen",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon="packaging/icons/lumen.ico" if sys.platform == "win32" else None,
    disable_windowed_traceback=False,
)
coll = COLLECT(
    exe,
    analysis.binaries,
    analysis.datas,
    strip=False,
    upx=False,
    name="Lumen",
)
if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="Lumen.app",
        icon=None,
        bundle_identifier="app.lumen.desktop",
        info_plist={
            "CFBundleDisplayName": "Lumen",
            "CFBundleName": "Lumen",
            "CFBundleShortVersionString": "0.3.0",
            "NSHighResolutionCapable": True,
        },
    )
