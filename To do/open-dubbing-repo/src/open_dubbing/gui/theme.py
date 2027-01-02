"""Colours and fonts. One dark theme, tuned for long waits in front of a progress bar."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QColor, QFont, QFontDatabase

ASSETS = Path(__file__).resolve().parent / "assets"

BG = QColor("#0A0C13")
SURFACE = QColor("#121623")
SURFACE_2 = QColor("#191E2E")
SURFACE_3 = QColor("#222839")
BORDER = QColor("#2A3147")
TEXT = QColor("#EEF1F8")
MUTED = QColor("#8C95AB")
DIM = QColor("#5A6279")

CYAN = QColor("#22D3EE")
VIOLET = QColor("#8B5CF6")
PINK = QColor("#F472B6")
GREEN = QColor("#34D399")
TEAL = QColor("#2DD4BF")
RED = QColor("#F87171")
AMBER = QColor("#FBBF24")

ORIGINAL_ACCENT = CYAN
DUB_ACCENT = VIOLET

FAMILY = "Inter"
_loaded = False


def load_fonts() -> str:
    """Register the bundled Inter font; fall back to the system UI font if that fails."""
    global _loaded, FAMILY
    if _loaded:
        return FAMILY
    _loaded = True
    ok = False
    for f in sorted((ASSETS / "fonts").glob("*.otf")):
        if QFontDatabase.addApplicationFont(str(f)) >= 0:
            ok = True
    if not ok:
        FAMILY = QFont().defaultFamily()
    return FAMILY


def font(px: float, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    f = QFont(FAMILY)
    f.setPixelSize(max(1, int(round(px))))
    f.setWeight(weight)
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return f


def alpha(c: QColor, a: float) -> QColor:
    q = QColor(c)
    q.setAlphaF(max(0.0, min(1.0, a)))
    return q


def mix(a: QColor, b: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, t))
    return QColor.fromRgbF(a.redF() + (b.redF() - a.redF()) * t, a.greenF() + (b.greenF() - a.greenF()) * t,
                           a.blueF() + (b.blueF() - a.blueF()) * t, a.alphaF() + (b.alphaF() - a.alphaF()) * t)


STYLESHEET = f"""
QToolTip {{ background: {SURFACE_3.name()}; color: {TEXT.name()}; border: 1px solid {BORDER.name()};
            padding: 6px 8px; border-radius: 6px; }}
QMessageBox {{ background: {SURFACE.name()}; }}
QMessageBox QLabel {{ color: {TEXT.name()}; font-size: 13px; }}
QMessageBox QPushButton {{ background: {SURFACE_3.name()}; color: {TEXT.name()}; border: 1px solid {BORDER.name()};
            border-radius: 8px; padding: 7px 18px; min-width: 70px; }}
QMessageBox QPushButton:hover {{ border-color: {CYAN.name()}; }}
QMessageBox QTextEdit {{ background: {BG.name()}; color: {MUTED.name()}; border: 1px solid {BORDER.name()}; }}
"""
