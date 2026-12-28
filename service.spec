# Build the small local control-plane service bundled inside the Electron app.
import os
import sys

from PyInstaller.utils.hooks import collect_all, collect_submodules

datas = [("lumen/static", "lumen/static")]
binaries = []
hiddenimports = []
for package in (
    "aiortc",
    "av",
    "fastapi",
    "starlette",
    "uvicorn",
    "websockets",
    "soundcard",
    "imageio_ffmpeg",
    "pyautogui",
    "pyperclip",
    "Xlib",
    "cryptography",
    "evdev",
):
    try:
        package_datas, package_bins, package_hidden = collect_all(package)
    except Exception:
        continue
    datas += package_datas
    binaries += package_bins
    hiddenimports += package_hidden
    hiddenimports += collect_submodules(package)

hiddenimports += [
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets.auto",
    "aiortc.codecs.h264",
    "aiortc.codecs.vpx",
    "aiortc.rtcdtlstransport",
    "cryptography.hazmat.bindings._rust",
]

sender = "native/target/release/lumen-sender" + (".exe" if sys.platform == "win32" else "")
if os.path.isfile(sender):
    binaries.append((sender, "."))
elif sys.platform != "darwin":
    raise SystemExit("Build the video sender first: cargo build --release --manifest-path native/Cargo.toml")

analysis = Analysis(
    ["run_desktop_service.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "notebook", "PySide6", "PyQt6"],
    noarchive=False,
    optimize=1,
)

# Keep glibc and other host-owned system libraries on the target machine.
# Bundling a newer libmvec/libc from the builder can make the sidecar fail
# on otherwise supported Ubuntu releases.
if sys.platform.startswith("linux"):
    analysis.exclude_system_libraries()
pyz = PYZ(analysis.pure)
exe = EXE(
    pyz,
    analysis.scripts,
    analysis.binaries,
    analysis.datas,
    [],
    name="Lumen-Service",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)
