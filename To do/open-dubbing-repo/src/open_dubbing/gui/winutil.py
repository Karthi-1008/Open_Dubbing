"""Small Windows niceties. Every function is a harmless no-op on other systems."""
from __future__ import annotations

import os
import subprocess
import sys

IS_WINDOWS = sys.platform == "win32"

_ES_CONTINUOUS = 0x80000000
_ES_SYSTEM_REQUIRED = 0x00000001


def set_app_id(app_id: str) -> None:
    """Give the process its own taskbar identity so Windows shows our icon, not Python's."""
    if not IS_WINDOWS:
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except Exception:
        pass


def keep_awake(on: bool) -> None:
    """Stop Windows from sleeping while a job runs (the screen may still turn off)."""
    if not IS_WINDOWS:
        return
    try:
        import ctypes
        flags = _ES_CONTINUOUS | (_ES_SYSTEM_REQUIRED if on else 0)
        ctypes.windll.kernel32.SetThreadExecutionState(flags)
    except Exception:
        pass


def reveal_in_folder(path: str) -> None:
    """Open the folder that holds `path` with the file selected."""
    path = os.path.normpath(path)
    try:
        if IS_WINDOWS:
            subprocess.Popen(["explorer", "/select,", path], creationflags=0x08000000)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", path])
        else:
            subprocess.Popen(["xdg-open", os.path.dirname(path)])
    except Exception:
        pass
