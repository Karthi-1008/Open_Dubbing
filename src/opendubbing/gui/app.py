"""Application entry point.

    OpenDubbing.exe                         open the app
    OpenDubbing.exe --version               print the version
    OpenDubbing.exe --self-test [--quick] [--self-test-report FILE]
                                        check the bundled ffmpeg, build the window off-screen and run a
                                        complete test job on a generated film. Exit code 0 = passed.
"""
from __future__ import annotations

import argparse
import os
import sys
import traceback


def _fix_std_streams() -> None:
    """A windowed (no console) exe has no stdout/stderr; give it harmless ones so print() can't crash."""
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))


def _palette():
    from PySide6.QtGui import QPalette
    from . import theme
    pal = QPalette()
    R = QPalette.ColorRole
    for role, col in ((R.Window, theme.SURFACE), (R.WindowText, theme.TEXT), (R.Base, theme.BG),
                      (R.AlternateBase, theme.SURFACE_2), (R.Text, theme.TEXT), (R.Button, theme.SURFACE_3),
                      (R.ButtonText, theme.TEXT), (R.Highlight, theme.VIOLET), (R.HighlightedText, theme.TEXT),
                      (R.ToolTipBase, theme.SURFACE_3), (R.ToolTipText, theme.TEXT), (R.Link, theme.CYAN),
                      (R.PlaceholderText, theme.DIM)):
        pal.setColor(role, col)
    pal.setColor(QPalette.ColorGroup.Disabled, R.Text, theme.DIM)
    pal.setColor(QPalette.ColorGroup.Disabled, R.ButtonText, theme.DIM)
    return pal


def _install_excepthook() -> None:
    """Show unexpected UI errors in a dialog instead of silently closing the window."""
    from PySide6.QtWidgets import QApplication, QMessageBox

    def hook(etype, value, tb):
        text = "".join(traceback.format_exception(etype, value, tb))
        try:
            sys.__stderr__ and sys.__stderr__.write(text)
        except Exception:
            pass
        if QApplication.instance() is not None:
            box = QMessageBox(QMessageBox.Icon.Critical, "Open Dubbing", "Something unexpected went wrong.",
                              QMessageBox.StandardButton.Ok)
            box.setDetailedText(text)
            box.exec()

    sys.excepthook = hook


def _create_app(argv):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication

    from .. import APP_ID, APP_NAME, __version__
    from . import theme, winutil
    from .main_window import make_app_icon

    winutil.set_app_id(APP_ID)
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setStyle("Fusion")
    app.setPalette(_palette())
    theme.load_fonts()
    app.setFont(theme.font(13))
    app.setStyleSheet(theme.STYLESHEET)
    app.setWindowIcon(make_app_icon())
    return app


def _self_test(full: bool, report: str | None) -> int:
    from .. import __version__
    from ..selftest import run_self_test
    from .main_window import MainWindow

    lines = []

    def log(s):
        lines.append(str(s))
        try:
            print(s, flush=True)
        except Exception:
            pass

    ok = False
    try:
        log(f"Open Dubbing {__version__} self-test ({'full' if full else 'quick'})")
        log(f"python : {sys.version.split()[0]}  frozen: {bool(getattr(sys, 'frozen', False))}")
        w = MainWindow()
        w.resize(1000, 720)
        img = w.grab()
        if w.tools is None:
            raise RuntimeError("ffmpeg not found: " + w.tools_error)
        log(f"window : ok ({img.width()}x{img.height()})")
        ok = run_self_test(full=full, log=log)
    except Exception:
        log(traceback.format_exc())
        log("SELF-TEST FAILED")
        ok = False
    if report:
        try:
            with open(report, "w", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
        except OSError:
            pass
    return 0 if ok else 1


def main(argv=None) -> int:
    _fix_std_streams()
    argv = list(sys.argv if argv is None else argv)
    ap = argparse.ArgumentParser(prog="Open Dubbing", add_help=True)
    ap.add_argument("--version", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--quick", action="store_true", help="with --self-test: only check ffmpeg and the window")
    ap.add_argument("--self-test-report", metavar="FILE")
    a, _unknown = ap.parse_known_args(argv[1:])

    if a.version:
        from .. import __version__
        print(f"Open Dubbing {__version__}")
        return 0

    app = _create_app(argv[:1])
    if a.self_test:
        return _self_test(full=not a.quick, report=a.self_test_report)

    _install_excepthook()
    from .main_window import MainWindow
    win = MainWindow()
    win.show()
    rc = app.exec()
    from PySide6.QtCore import QThreadPool
    QThreadPool.globalInstance().waitForDone(3000)
    return rc


if __name__ == "__main__":
    sys.exit(main())
