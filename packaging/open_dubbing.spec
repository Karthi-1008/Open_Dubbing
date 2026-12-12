# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for Open Dubbing.
#
#   pyinstaller --noconfirm --clean packaging/open_dubbing.spec              -> dist/OpenDubbing.exe  (single file)
#   set OPEN_DUBBING_ONEDIR=1 & pyinstaller ... packaging/open_dubbing.spec       -> dist/Open Dubbing/     (portable folder)
#
# FFmpeg must be in vendor/ffmpeg first (scripts/get_ffmpeg.ps1). The build scripts do all of this.
import os
import sys
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parent
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))
from open_dubbing import APP_SLUG, __version__  # noqa: E402

ONEDIR = os.environ.get("OPEN_DUBBING_ONEDIR", "") == "1"
FFDIR = Path(os.environ.get("OPEN_DUBBING_FFMPEG_DIR") or ROOT / "vendor" / "ffmpeg")
EXE_EXT = ".exe" if sys.platform == "win32" else ""
for tool in ("ffmpeg", "ffprobe"):
    if not (FFDIR / f"{tool}{EXE_EXT}").is_file():
        raise SystemExit(f"{FFDIR / (tool + EXE_EXT)} is missing. Run scripts/get_ffmpeg.ps1 first.")

datas = [(str(SRC / "open_dubbing" / "gui" / "assets"), "open_dubbing/gui/assets")]

EXCLUDES = [
    "tkinter", "lib2to3", "pytest", "IPython", "matplotlib",
    "scipy", "pandas", "PIL", "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtOpenGL",
    "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtXml", "PySide6.QtDBus", "PySide6.QtPdf",
    "PySide6.QtConcurrent", "PySide6.QtPrintSupport", "PySide6.QtSvg", "PySide6.QtOpenGLWidgets",
]

a = Analysis(
    [str(ROOT / "packaging" / "entry.py")],
    pathex=[str(SRC)],
    binaries=[],
    datas=datas,
    hiddenimports=[],
    hookspath=[],
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
)

# Drop large Qt files the app never uses (software OpenGL renderer, Qt's own translations).
DROP = ("opengl32sw.dll", "/translations/", "\\translations\\")
a.binaries = [b for b in a.binaries if not any(d in b[0].replace("\\", "/").lower() or d in b[1].lower()
                                                 for d in DROP)]
a.datas = [d for d in a.datas if "translations" not in d[0].replace("\\", "/").lower().split("/")[:3]]

# FFmpeg is added after the analysis, as plain files: PyInstaller must not analyse ffmpeg.exe and
# copy its DLLs a second time. They land in <app>/ffmpeg/, where the engine looks for them.
a.datas += [(f"ffmpeg/{f.name}", str(f), "DATA") for f in sorted(FFDIR.iterdir())
            if f.is_file() and not f.name.lower().startswith("ffplay")]

pyz = PYZ(a.pure)

ICON = str(ROOT / "packaging" / "icon.ico")
VERSION_FILE = ROOT / "build" / "version_info.txt"
common = dict(
    name=APP_SLUG,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,                       # UPX makes antivirus false positives much more likely
    console=False,                   # a window app: no black console box
    disable_windowed_traceback=False,
    icon=ICON,
    version=str(VERSION_FILE) if VERSION_FILE.is_file() and sys.platform == "win32" else None,
)

if ONEDIR:
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, **common)
    coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name=APP_SLUG)
else:
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], runtime_tmpdir=None, **common)
