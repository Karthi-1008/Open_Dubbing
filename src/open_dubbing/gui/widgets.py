"""Custom-painted widgets: drop zones, the save-to bar, the main button and the progress bar."""
from __future__ import annotations

import math
import os
import random
import time
from typing import Callable, List, Optional

from PySide6.QtCore import (QEasingCurve, QPointF, QRectF, QSize, Qt, QTimer,
                            QVariantAnimation, Signal)
from PySide6.QtGui import (QBrush, QColor, QFont, QFontMetrics, QLinearGradient, QPainter,
                           QPainterPath, QPen, QRadialGradient)
from PySide6.QtWidgets import QAbstractButton, QFileDialog, QSizePolicy, QWidget

from . import icons, theme
from .theme import alpha

VIDEO_FILTER = ("Videos (*.mkv *.mp4 *.m4v *.avi *.mov *.ts *.m2ts *.mts *.webm *.wmv *.flv *.mpg *.mpeg "
                "*.vob *.3gp *.ogv *.divx *.rmvb *.asf);;All files (*)")


def _hover_anim(widget: QWidget, setter: Callable[[float], None]) -> QVariantAnimation:
    a = QVariantAnimation(widget)
    a.setDuration(180)
    a.setEasingCurve(QEasingCurve.Type.OutCubic)
    a.valueChanged.connect(lambda v: (setter(float(v)), widget.update()))
    return a


def _animate(anim: QVariantAnimation, start: float, end: float) -> None:
    anim.stop()
    anim.setStartValue(start)
    anim.setEndValue(end)
    anim.start()


def _elide(text: str, f: QFont, width: float, mode=Qt.TextElideMode.ElideMiddle) -> str:
    return QFontMetrics(f).elidedText(text, mode, int(max(10, width)))


# A focus ring is shown only for keyboard navigation (Tab / shortcuts), not after a mouse click.
_KB_REASONS = (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason,
               Qt.FocusReason.ShortcutFocusReason)


def _focus_ring(p: QPainter, rect: QRectF, radius: float, color: QColor) -> None:
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(alpha(color, 0.9), 2))
    p.drawRoundedRect(rect, radius, radius)


# =============================================================================== DropZone
class DropZone(QWidget):
    """Big card: drop a video on it or click it to browse."""

    fileSelected = Signal(str)
    filesDropped = Signal(list)          # several files dropped at once
    cleared = Signal()

    def __init__(self, title: str, subtitle: str, accent: QColor, icon: str, parent=None):
        super().__init__(parent)
        self.title, self.subtitle, self.accent, self.icon = title, subtitle, accent, icon
        self.path: Optional[str] = None
        self.meta = ""
        self.error = ""
        self.busy = False
        self._enabled = True
        self._hover = 0.0
        self._drag = False
        self._close_hover = False
        self._hovering = False
        self._kb = False
        self._t = 0.0
        self._anim = _hover_anim(self, self._set_hover)
        self._spin = 0.0
        self._spin_timer = QTimer(self)
        self._spin_timer.setInterval(16)
        self._spin_timer.timeout.connect(self._tick)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumSize(280, 220)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAccessibleName(title)
        self.setToolTip("Drop a video here, or click to choose one")

    # ---------------------------------------------------------------- state
    def _set_hover(self, v: float) -> None:
        self._hover = v

    def _tick(self) -> None:
        self._spin = (self._spin + 6) % 360
        self._t += 0.016
        self.update()

    def _sync_timer(self) -> None:
        """The animation timer runs only while something moves (spinner, hover, drag)."""
        need = self.busy or self._drag or (self._hovering and self._enabled)
        if need and not self._spin_timer.isActive():
            self._spin_timer.start()
        elif not need and self._spin_timer.isActive():
            self._spin_timer.stop()

    def set_interactive(self, on: bool) -> None:
        self._enabled = on
        self.setCursor(Qt.CursorShape.PointingHandCursor if on else Qt.CursorShape.ArrowCursor)
        self._sync_timer()
        self.update()

    def set_file(self, path: str) -> None:
        self.path, self.meta, self.error = path, "", ""
        self.update()

    def set_busy(self, on: bool) -> None:
        self.busy = on
        self._sync_timer()
        self.update()

    def set_meta(self, text: str) -> None:
        self.meta, self.error = text, ""
        self.update()

    def set_error(self, text: str) -> None:
        self.error = text
        self.update()

    def clear(self) -> None:
        self.path, self.meta, self.error = None, "", ""
        self.set_busy(False)
        self.update()

    @property
    def ready(self) -> bool:
        return bool(self.path) and not self.error and not self.busy and bool(self.meta)

    # ---------------------------------------------------------------- geometry
    def _close_rect(self) -> QRectF:
        return QRectF(self.width() - 46, 14, 30, 30)

    # ---------------------------------------------------------------- events
    def enterEvent(self, e):
        self._hovering = True
        if self._enabled:
            _animate(self._anim, self._hover, 1.0)
        self._sync_timer()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._hovering = False
        _animate(self._anim, self._hover, 0.0)
        self._close_hover = False
        self._sync_timer()
        super().leaveEvent(e)

    def focusInEvent(self, e):
        self._kb = e.reason() in _KB_REASONS
        super().focusInEvent(e)
        self.update()

    def focusOutEvent(self, e):
        self._kb = False
        super().focusOutEvent(e)
        self.update()

    def keyPressEvent(self, e):
        if self._enabled and e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.browse()
            return
        if self._enabled and self.path and e.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.clear()
            self.cleared.emit()
            return
        super().keyPressEvent(e)

    def mouseMoveEvent(self, e):
        over = bool(self.path) and self._enabled and self._close_rect().contains(e.position())
        if over != self._close_hover:
            self._close_hover = over
            self.update()
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if not self._enabled or e.button() != Qt.MouseButton.LeftButton:
            return
        if self.path and self._close_rect().contains(e.position()):
            self.clear()
            self.cleared.emit()
            return
        self.browse()

    def browse(self) -> None:
        """Open the file picker (also used by the Ctrl+O shortcut and the keyboard)."""
        if not self._enabled:
            return
        start = os.path.dirname(self.path) if self.path else ""
        path, _ = QFileDialog.getOpenFileName(self, f"Choose the {self.title.lower()}", start, VIDEO_FILTER)
        if path:
            self.fileSelected.emit(os.path.normpath(path))

    def dragEnterEvent(self, e):
        md = e.mimeData()
        if self._enabled and md.hasUrls() and any(u.isLocalFile() for u in md.urls()):
            e.acceptProposedAction()
            self._drag = True
            _animate(self._anim, self._hover, 1.0)
            self._sync_timer()
            self.update()
        else:
            e.ignore()

    def dragLeaveEvent(self, e):
        self._drag = False
        _animate(self._anim, self._hover, 0.0)
        self._sync_timer()
        self.update()

    def dropEvent(self, e):
        self._drag = False
        _animate(self._anim, self._hover, 0.0)
        files = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        files = [os.path.normpath(f) for f in files if os.path.isfile(f)]
        if files:
            e.acceptProposedAction()
            if len(files) > 1:
                self.filesDropped.emit(files)
            else:
                self.fileSelected.emit(files[0])
        self._sync_timer()
        self.update()

    # ---------------------------------------------------------------- paint
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        rad = 22.0
        h = self._hover if self._enabled else 0.0
        has = bool(self.path)
        acc = theme.RED if self.error else self.accent

        # glow behind the card on hover / drag / filled
        glow = (0.10 * h) + (0.08 if has and not self.error else 0) + (0.10 if self._drag else 0)
        if glow > 0:
            for i in range(5):
                p.setPen(QPen(alpha(acc, glow * (1 - i / 5) * 0.6), 2))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(r.adjusted(-i * 1.2, -i * 1.2, i * 1.2, i * 1.2), rad + i, rad + i)

        bg = QLinearGradient(r.topLeft(), r.bottomLeft())
        bg.setColorAt(0, theme.mix(theme.SURFACE_2, acc, 0.05 + 0.05 * h + (0.08 if self._drag else 0)))
        bg.setColorAt(1, theme.SURFACE)
        p.setBrush(bg)
        if has:
            pen = QPen(alpha(acc, 0.55 + 0.25 * h), 1.6)
        else:
            pen = QPen(theme.mix(theme.BORDER, acc, 0.15 + 0.7 * h), 1.6)
            pen.setStyle(Qt.PenStyle.CustomDashLine)
            pen.setDashPattern([5, 4])
            pen.setDashOffset(self._t * 4)            # "marching ants" while hovered / dragging
        if not self._enabled:
            pen.setColor(alpha(pen.color(), 0.45))
        p.setPen(pen)
        p.drawRoundedRect(r, rad, rad)

        # icon badge
        cx = r.center().x()
        top = r.top() + max(24.0, (r.height() - 214) / 2)
        bob = math.sin(self._t * 2.6) * 2.5 if (not has and self._enabled and (self._hovering or self._drag)) else 0.0
        badge = QRectF(cx - 36, top + bob, 72, 72)
        rg = QRadialGradient(badge.center(), 46)
        rg.setColorAt(0, alpha(acc, 0.30 + 0.10 * h))
        rg.setColorAt(1, alpha(acc, 0.06))
        p.setPen(QPen(alpha(acc, 0.35), 1.2))
        p.setBrush(rg)
        p.drawEllipse(badge)
        draw = {"film": icons.film, "voice": icons.voice}[self.icon]
        draw(p, badge.adjusted(19, 19, -19, -19), theme.mix(acc, theme.TEXT, 0.25))
        if has and not self.busy:
            small = QRectF(badge.right() - 22, badge.bottom() - 22, 24, 24)
            p.setPen(QPen(theme.SURFACE, 2.5))
            p.setBrush(theme.RED if self.error else acc)
            p.drawEllipse(small)
            (icons.cross if self.error else icons.check)(p, small.adjusted(4, 4, -4, -4), theme.BG, 2.4)
        if self.busy:
            arc_pen = QPen(alpha(acc, 0.9), 2.6)
            arc_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(arc_pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawArc(badge.adjusted(-5, -5, 5, 5), int(-self._spin * 16), 90 * 16)

        # texts
        y = badge.bottom() + 20
        tw = r.width() - 48
        f = theme.font(18, QFont.Weight.DemiBold)
        p.setFont(f)
        p.setPen(theme.TEXT if self._enabled else theme.MUTED)
        p.drawText(QRectF(r.left() + 24, y, tw, 26), Qt.AlignmentFlag.AlignCenter, self.title)
        y += 26
        f = theme.font(13)
        p.setFont(f)
        p.setPen(theme.MUTED)
        p.drawText(QRectF(r.left() + 24, y, tw, 20), Qt.AlignmentFlag.AlignCenter, self.subtitle)
        y += 34

        if not has:
            f = theme.font(12.5, QFont.Weight.Medium)
            p.setFont(f)
            text = "Release to add this video" if self._drag else "Drop video here  ·  or click to browse"
            pw = QFontMetrics(f).horizontalAdvance(text) + 32
            pill = QRectF(cx - pw / 2, y, pw, 32)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(alpha(acc, 0.08 + 0.10 * h))
            p.drawRoundedRect(pill, 16, 16)
            p.setPen(theme.mix(theme.MUTED, acc, 0.35 + 0.5 * h))
            p.drawText(pill, Qt.AlignmentFlag.AlignCenter, text)
        else:
            f = theme.font(14, QFont.Weight.Medium)
            p.setFont(f)
            p.setPen(theme.TEXT)
            name = _elide(os.path.basename(self.path), f, tw)
            p.drawText(QRectF(r.left() + 24, y, tw, 22), Qt.AlignmentFlag.AlignCenter, name)
            y += 24
            f = theme.font(12.5)
            p.setFont(f)
            if self.error:
                p.setPen(theme.RED)
                msg = _elide(self.error, f, tw, Qt.TextElideMode.ElideRight)
            elif self.busy:
                p.setPen(theme.MUTED)
                msg = "Reading the video…"
            else:
                p.setPen(theme.MUTED)
                msg = self.meta
            p.drawText(QRectF(r.left() + 24, y, tw, 20), Qt.AlignmentFlag.AlignCenter, msg)

            if self._enabled:            # remove button
                cr = self._close_rect()
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(alpha(theme.TEXT, 0.12 if self._close_hover else 0.05))
                p.drawEllipse(cr)
                icons.cross(p, cr.adjusted(6, 6, -6, -6), theme.TEXT if self._close_hover else theme.MUTED, 1.8)
        if self._kb and self._enabled:
            _focus_ring(p, r.adjusted(-1, -1, 1, 1), rad + 1, acc)
        p.end()


# =============================================================================== Connector
class Connector(QAbstractButton):
    """Round '+' between the two drop zones. Hover it and it becomes a swap button
    (handy when the two videos were dropped the wrong way round)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._hover = 0.0
        self._kb = False
        self._enabled = True
        self._anim = _hover_anim(self, self._set_hover)
        self.setFixedSize(36, 36)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setToolTip("Swap the original and the dubbed video")
        self.setAccessibleName("Swap the two videos")

    def _set_hover(self, v):
        self._hover = v

    def set_interactive(self, on: bool):
        self._enabled = on
        self.setEnabled(on)
        self.update()

    def enterEvent(self, e):
        _animate(self._anim, self._hover, 1.0)
        super().enterEvent(e)

    def leaveEvent(self, e):
        _animate(self._anim, self._hover, 0.0)
        super().leaveEvent(e)

    def focusInEvent(self, e):
        self._kb = e.reason() in _KB_REASONS
        super().focusInEvent(e)
        self.update()

    def focusOutEvent(self, e):
        self._kb = False
        super().focusOutEvent(e)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(2, 2, 32, 32)
        h = self._hover if self._enabled else 0.0
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, alpha(theme.CYAN, 0.35 + 0.5 * h))
        g.setColorAt(1, alpha(theme.VIOLET, 0.35 + 0.5 * h))
        p.setPen(QPen(g, 1.4))
        p.setBrush(theme.mix(theme.SURFACE_2, theme.SURFACE_3, h))
        p.drawEllipse(r)
        inner = r.adjusted(7, 7, -7, -7)
        col = theme.mix(theme.MUTED, theme.TEXT, h)
        p.setOpacity(1.0 - h)
        icons.plus(p, inner, col)
        p.setOpacity(h)
        icons.swap(p, inner, col)
        p.setOpacity(1.0)
        if self._kb and self._enabled:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(alpha(theme.CYAN, 0.9), 2))
            p.drawEllipse(r.adjusted(-1, -1, 1, 1))
        p.end()


# =============================================================================== SaveToBar
class SaveToBar(QWidget):
    """'Save to' pill with the export folder; click it to change the folder."""

    folderChanged = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.folder = ""
        self._enabled = True
        self._hover = 0.0
        self._anim = _hover_anim(self, self._set_hover)
        self._kb = False
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedHeight(58)
        self.setMinimumWidth(420)
        self.setMaximumWidth(620)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName("Export location")
        self.setToolTip("Choose the folder where the finished video is saved")

    def _set_hover(self, v):
        self._hover = v

    def set_interactive(self, on: bool):
        self._enabled = on
        self.setCursor(Qt.CursorShape.PointingHandCursor if on else Qt.CursorShape.ArrowCursor)
        self.update()

    def set_folder(self, folder: str):
        self.folder = folder
        self.update()

    def enterEvent(self, e):
        if self._enabled:
            _animate(self._anim, self._hover, 1.0)
        super().enterEvent(e)

    def leaveEvent(self, e):
        _animate(self._anim, self._hover, 0.0)
        super().leaveEvent(e)

    def mouseReleaseEvent(self, e):
        if not self._enabled or e.button() != Qt.MouseButton.LeftButton:
            return
        self.browse()

    def browse(self) -> None:
        if not self._enabled:
            return
        d = QFileDialog.getExistingDirectory(self, "Choose where to save the finished video", self.folder or "")
        if d:
            self.folder = os.path.normpath(d)
            self.update()
            self.folderChanged.emit(self.folder)

    def focusInEvent(self, e):
        self._kb = e.reason() in _KB_REASONS
        super().focusInEvent(e)
        self.update()

    def focusOutEvent(self, e):
        self._kb = False
        super().focusOutEvent(e)
        self.update()

    def keyPressEvent(self, e):
        if self._enabled and e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.browse()
            return
        super().keyPressEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        h = self._hover if self._enabled else 0.0
        p.setPen(QPen(theme.mix(theme.BORDER, theme.CYAN, 0.6 * h), 1.3))
        p.setBrush(theme.mix(theme.SURFACE, theme.SURFACE_2, 0.6 + 0.4 * h))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        ic = QRectF(r.left() + 9, r.top() + 9, r.height() - 18, r.height() - 18)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(alpha(theme.AMBER, 0.14))
        p.drawEllipse(ic)
        icons.folder(p, ic.adjusted(9, 9, -9, -9), theme.AMBER)
        x = ic.right() + 14
        change_w = 92
        tw = r.right() - change_w - x
        p.setFont(theme.font(11, QFont.Weight.DemiBold))
        p.setPen(theme.DIM)
        p.drawText(QRectF(x, r.top() + 9, tw, 16), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   "SAVE TO")
        f = theme.font(13.5, QFont.Weight.Medium)
        p.setFont(f)
        p.setPen(theme.TEXT if self.folder else theme.MUTED)
        txt = self.folder or "Choose an export folder"
        p.drawText(QRectF(x, r.top() + 26, tw, 22), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   _elide(txt, f, tw))
        p.setFont(theme.font(13, QFont.Weight.DemiBold))
        p.setPen(theme.mix(theme.CYAN, theme.TEXT, 0.3 * h) if self._enabled else theme.DIM)
        p.drawText(QRectF(r.right() - change_w, r.top(), change_w - 18, r.height()),
                   Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, "Change")
        if self._kb and self._enabled:
            _focus_ring(p, r, r.height() / 2, theme.CYAN)
        p.end()


# =============================================================================== Main button
class ActionButton(QAbstractButton):
    """The big Start / Cancel button."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.mode = "start"            # start | cancel | busy | done
        self._hover = 0.0
        self._anim = _hover_anim(self, self._set_hover)
        self._t0 = time.monotonic()
        self._pulse = QTimer(self)
        self._pulse.setInterval(33)
        self._pulse.timeout.connect(self.update)
        self.setFixedSize(236, 56)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setText("Start")
        self._kb = False

    def _set_hover(self, v):
        self._hover = v

    def set_mode(self, mode: str, text: str):
        self.mode = mode
        self.setText(text)
        self.setEnabled(mode != "busy")
        self._sync_pulse()
        self.update()

    def _sync_pulse(self) -> None:
        """The breathing glow runs only in the 'start' and 'done' modes while the button is enabled."""
        if self.isEnabled() and self.mode in ("start", "done"):
            if not self._pulse.isActive():
                self._pulse.start()
        elif self._pulse.isActive():
            self._pulse.stop()

    def changeEvent(self, e):
        super().changeEvent(e)
        self._sync_pulse()
        self.update()

    def showEvent(self, e):
        super().showEvent(e)
        self.changeEvent(e)

    def enterEvent(self, e):
        _animate(self._anim, self._hover, 1.0)
        super().enterEvent(e)

    def leaveEvent(self, e):
        _animate(self._anim, self._hover, 0.0)
        super().leaveEvent(e)

    def focusInEvent(self, e):
        self._kb = e.reason() in _KB_REASONS
        super().focusInEvent(e)
        self.update()

    def focusOutEvent(self, e):
        self._kb = False
        super().focusOutEvent(e)
        self.update()

    def sizeHint(self):
        return QSize(236, 56)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        rad = r.height() / 2
        h = self._hover
        down = self.isDown()
        on = self.isEnabled()
        done = self.mode == "done"
        if self.mode in ("start", "done") and on:
            c0, c1, c2 = ((theme.TEAL, theme.GREEN, theme.mix(theme.GREEN, theme.CYAN, 0.4)) if done
                          else (theme.CYAN, theme.VIOLET, theme.PINK))
            glow = theme.GREEN if done else theme.VIOLET
            t = time.monotonic() - self._t0
            breathe = 0.5 + 0.5 * math.sin(t * 2.2)
            for i in range(4):
                p.setPen(QPen(alpha(glow, (0.10 + 0.08 * breathe + 0.1 * h) * (1 - i / 4)), 2))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(r.adjusted(-i * 1.5, -i * 1.5, i * 1.5, i * 1.5), rad + i * 1.5, rad + i * 1.5)
            g = QLinearGradient(r.topLeft(), r.topRight())
            shift = 0.12 * h
            g.setColorAt(0, theme.mix(c0, theme.TEXT, shift))
            g.setColorAt(0.55, theme.mix(c1, theme.TEXT, shift))
            g.setColorAt(1, theme.mix(c2, theme.TEXT, shift))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(g)
            p.drawRoundedRect(r, rad, rad)
            if down:
                p.setBrush(alpha(theme.BG, 0.2))
                p.drawRoundedRect(r, rad, rad)
            fg = QColor("#0B0D16")
            ic_draw = icons.folder if done else icons.play
        elif self.mode in ("cancel", "busy"):
            p.setPen(QPen(alpha(theme.RED, 0.55 + 0.35 * h), 1.5))
            p.setBrush(alpha(theme.RED, 0.08 + 0.08 * h + (0.08 if down else 0)))
            p.drawRoundedRect(r, rad, rad)
            fg = theme.RED if self.mode == "cancel" else theme.MUTED
            ic_draw = icons.stop
        else:                                       # start, disabled
            p.setPen(QPen(theme.BORDER, 1.3))
            p.setBrush(theme.SURFACE_2)
            p.drawRoundedRect(r, rad, rad)
            fg = theme.DIM
            ic_draw = icons.play
        f = theme.font(16, QFont.Weight.Bold)
        p.setFont(f)
        tw = QFontMetrics(f).horizontalAdvance(self.text())
        total = tw + 30
        x = r.center().x() - total / 2
        ic_draw(p, QRectF(x, r.center().y() - 10, 20, 20), fg)
        p.setPen(fg)
        p.drawText(QRectF(x + 30, r.top(), tw + 4, r.height()), Qt.AlignmentFlag.AlignVCenter, self.text())
        if self._kb and on:
            _focus_ring(p, r.adjusted(-2, -2, 2, 2), rad + 2, theme.CYAN)
        p.end()


# =============================================================================== Secondary button
class PillButton(QAbstractButton):
    """Small rounded button with an icon (used for 'Play video' and 'New video')."""

    def __init__(self, text: str, icon: Callable, accent: QColor, parent=None):
        super().__init__(parent)
        self.setText(text)
        self._icon = icon
        self.accent = accent
        self._hover = 0.0
        self._kb = False
        self._anim = _hover_anim(self, self._set_hover)
        f = theme.font(13.5, QFont.Weight.DemiBold)
        self.setFixedSize(QFontMetrics(f).horizontalAdvance(text) + 64, 44)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(text)

    def _set_hover(self, v):
        self._hover = v

    def enterEvent(self, e):
        _animate(self._anim, self._hover, 1.0)
        super().enterEvent(e)

    def leaveEvent(self, e):
        _animate(self._anim, self._hover, 0.0)
        super().leaveEvent(e)

    def focusInEvent(self, e):
        self._kb = e.reason() in _KB_REASONS
        super().focusInEvent(e)
        self.update()

    def focusOutEvent(self, e):
        self._kb = False
        super().focusOutEvent(e)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        h = self._hover
        rad = r.height() / 2
        p.setPen(QPen(theme.mix(theme.BORDER, self.accent, 0.35 + 0.5 * h), 1.4))
        p.setBrush(theme.mix(theme.SURFACE_2, self.accent, 0.06 + 0.08 * h + (0.06 if self.isDown() else 0.0)))
        p.drawRoundedRect(r, rad, rad)
        self._icon(p, QRectF(r.left() + 14, r.center().y() - 9, 18, 18), theme.mix(self.accent, theme.TEXT, 0.2))
        p.setFont(theme.font(13.5, QFont.Weight.DemiBold))
        p.setPen(theme.mix(theme.MUTED, theme.TEXT, 0.4 + 0.6 * h))
        p.drawText(QRectF(r.left() + 38, r.top(), r.width() - 44, r.height()),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.text())
        if self._kb:
            _focus_ring(p, r.adjusted(-1, -1, 1, 1), rad + 1, self.accent)
        p.end()


# =============================================================================== Steps
class StepBar(QWidget):
    """'1 Original  -  2 Dubbed  -  3 Start': shows where the user is. Levels: 0 = to do, 1 = next, 2 = done."""

    LABELS = ("Original", "Dubbed", "Start")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.levels = [1, 0, 0]
        self._font = theme.font(13, QFont.Weight.DemiBold)
        fm = QFontMetrics(self._font)
        self._w = [fm.horizontalAdvance(t) for t in self.LABELS]
        self.setFixedSize(int(3 * 36 + sum(self._w) + 2 * 56 + 8), 64)
        self.setAccessibleName("Steps")

    def set_levels(self, levels) -> None:
        levels = list(levels)
        if levels != self.levels:
            self.levels = levels
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        accents = (theme.CYAN, theme.VIOLET, theme.PINK)
        cy = self.height() / 2
        x = 4.0
        for i, label in enumerate(self.LABELS):
            lv, acc = self.levels[i], accents[i]
            c = QRectF(x, cy - 13, 26, 26)
            if lv == 2:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(acc)
                p.drawEllipse(c)
                icons.check(p, c.adjusted(5, 5, -5, -5), theme.BG, 2.2)
            else:
                if lv == 1:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(alpha(acc, 0.16))
                    p.drawEllipse(c.adjusted(-4, -4, 4, 4))
                    p.setPen(QPen(acc, 1.8))
                    p.setBrush(alpha(acc, 0.12))
                else:
                    p.setPen(QPen(theme.BORDER, 1.5))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(c)
                p.setFont(theme.font(12, QFont.Weight.Bold))
                p.setPen(acc if lv == 1 else theme.DIM)
                p.drawText(c, Qt.AlignmentFlag.AlignCenter, str(i + 1))
            p.setFont(self._font)
            p.setPen(theme.TEXT if lv >= 1 else theme.DIM)
            p.drawText(QRectF(x + 36, 0, self._w[i] + 6, self.height()),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, label)
            x += 36 + self._w[i]
            if i < len(self.LABELS) - 1:
                x += 14
                p.setPen(QPen(alpha(acc, 0.7) if lv == 2 else theme.BORDER, 1.6))
                p.drawLine(QPointF(x, cy), QPointF(x + 28, cy))
                x += 28 + 14
        p.end()


# =============================================================================== Progress
class _Particle:
    __slots__ = ("x", "y", "vx", "vy", "life", "age", "size", "color")


class GlowProgress(QWidget):
    """Wide animated progress bar: gradient fill with glow, moving shimmer, a bright 'comet'
    head with sparks, an eased percentage and the current stage. Built to be nice to watch."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.state = "idle"              # idle | running | done | error | cancelled
        self.target = 0.0
        self.shown = 0.0
        self.stage = ""
        self.step_text = ""
        self.eta = ""
        self.message = ""
        self._phase = 0.0
        self._done_t = 0.0
        self._last = time.monotonic()
        self._parts: List[_Particle] = []
        self._spawn_acc = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)
        self.setMinimumHeight(118)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAccessibleName("Progress")

    # ---------------------------------------------------------------- API
    def reset(self, message: str = ""):
        self.state, self.target, self.shown = "idle", 0.0, 0.0
        self.stage = self.step_text = self.eta = ""
        self.message = message
        self._parts.clear()
        self._timer.stop()
        self.update()

    def start(self):
        self.state, self.target, self.shown = "running", 0.0, 0.0
        self.stage, self.step_text, self.eta, self.message = "Starting…", "", "", ""
        self._parts.clear()
        self._last = time.monotonic()
        self._timer.start()
        self.update()

    def set_progress(self, fraction: float, stage: str, step: int, steps: int, eta: Optional[float]):
        if self.state != "running":
            return
        self.target = max(self.target, min(1.0, fraction))
        self.stage = stage
        self.step_text = f"Step {step} of {steps}"
        self.eta = format_eta(eta)
        self.setAccessibleDescription(f"{int(self.target * 100)} percent, {stage}")

    def finish(self, message: str):
        self.state, self.target, self.message = "done", 1.0, message
        self.eta = ""
        self._done_t = time.monotonic()
        self._timer.start()

    def fail(self, message: str, cancelled: bool = False):
        self.state = "cancelled" if cancelled else "error"
        self.message = message
        self.eta = ""
        self._parts.clear()
        self._done_t = time.monotonic()
        self._timer.start()

    @property
    def percent(self) -> int:
        return int(math.floor(self.shown * 100 + 1e-6))

    # ---------------------------------------------------------------- animation
    def _tick(self):
        now = time.monotonic()
        dt = min(0.05, now - self._last)
        self._last = now
        self._phase += dt
        # ease the displayed value towards the real one
        k = 1 - math.exp(-dt * (9.0 if self.state == "done" else 4.5))
        self.shown += (self.target - self.shown) * k
        if abs(self.target - self.shown) < 0.0004:
            self.shown = self.target
        if self.state == "running":
            self._spawn_acc += dt * 38
        while self._spawn_acc >= 1:
            self._spawn_acc -= 1
            self._spawn()
        alive = []
        for q in self._parts:
            q.age += dt
            if q.age < q.life:
                q.x += q.vx * dt
                q.y += q.vy * dt
                q.vy *= 0.97
                alive.append(q)
        self._parts = alive
        if self.state != "running" and not self._parts and self.shown == self.target \
                and now - self._done_t > 2.0:
            self._timer.stop()
        self.update()

    def _bar_rect(self) -> QRectF:
        return QRectF(16, 58, self.width() - 32, 18)

    def _spawn(self):
        b = self._bar_rect()
        if self.shown <= 0.002:
            return
        q = _Particle()
        q.x = b.left() + b.width() * self.shown - random.uniform(0, 6)
        q.y = b.center().y() + random.uniform(-4, 4)
        q.vx = random.uniform(-70, -15)
        q.vy = random.uniform(-38, 38)
        q.life = random.uniform(0.45, 1.1)
        q.age = 0.0
        q.size = random.uniform(1.0, 2.6)
        q.color = random.choice([theme.TEXT, theme.PINK, theme.CYAN, theme.VIOLET])
        self._parts.append(q)

    # ---------------------------------------------------------------- paint
    def _colors(self):
        if self.state == "done":
            return [theme.TEAL, theme.GREEN, theme.mix(theme.GREEN, theme.TEXT, 0.3)]
        if self.state == "error":
            return [theme.mix(theme.RED, theme.PINK, 0.4), theme.RED, theme.RED]
        if self.state == "cancelled":
            return [theme.DIM, theme.MUTED, theme.MUTED]
        return [theme.CYAN, theme.VIOLET, theme.PINK]

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        b = self._bar_rect()
        W = self.width()
        c0, c1, c2 = self._colors()

        # ---- header row: percentage + stage on the left, time left on the right
        if self.state == "idle":
            p.setFont(theme.font(15, QFont.Weight.DemiBold))
            p.setPen(theme.MUTED)
            p.drawText(QRectF(16, 6, W - 32, 34), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       "Ready")
            p.setFont(theme.font(13))
            p.setPen(theme.DIM)
            p.drawText(QRectF(16, 6, W - 32, 34), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       self.message or "Add both videos, then press Start")
        else:
            if self.state == "done":
                big, col = "Done", theme.GREEN
            elif self.state == "error":
                big, col = "Stopped", theme.RED
            elif self.state == "cancelled":
                big, col = "Cancelled", theme.MUTED
            else:
                big, col = f"{self.percent}%", theme.TEXT
            fb = theme.font(32, QFont.Weight.Bold)
            p.setFont(fb)
            bw = QFontMetrics(fb).horizontalAdvance(big)
            if self.state == "running":
                g = QLinearGradient(16, 0, 16 + bw, 0)
                g.setColorAt(0, theme.TEXT)
                g.setColorAt(1, theme.mix(theme.TEXT, theme.PINK, 0.35))
                p.setPen(QPen(QBrush(g), 1))
            else:
                p.setPen(col)
            p.drawText(QRectF(16, 0, bw + 4, 46), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, big)
            x = 16 + bw + 16
            if self.state == "running":
                p.setFont(theme.font(14, QFont.Weight.DemiBold))
                p.setPen(theme.TEXT)
                p.drawText(QRectF(x, 5, W - x - 220, 20), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                           self.stage)
                p.setFont(theme.font(12))
                p.setPen(theme.DIM)
                p.drawText(QRectF(x, 24, W - x - 220, 18), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                           self.step_text)
                p.setFont(theme.font(13, QFont.Weight.Medium))
                p.setPen(theme.MUTED)
                p.drawText(QRectF(W - 236, 0, 220, 46), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                           self.eta)
            else:
                f = theme.font(13.5, QFont.Weight.Medium)
                p.setFont(f)
                p.setPen(theme.RED if self.state == "error" else theme.MUTED)
                p.drawText(QRectF(x, 0, W - x - 16, 46), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                           _elide(self.message, f, W - x - 16, Qt.TextElideMode.ElideMiddle))

        # ---- track
        rad = b.height() / 2
        p.setPen(QPen(alpha(theme.BORDER, 0.9), 1))
        p.setBrush(theme.mix(theme.BG, theme.SURFACE_2, 0.7))
        p.drawRoundedRect(b, rad, rad)
        # faint tick marks every 10 %
        p.setPen(QPen(alpha(theme.TEXT, 0.05), 1))
        for i in range(1, 10):
            x = b.left() + b.width() * i / 10
            p.drawLine(QPointF(x, b.top() + 5), QPointF(x, b.bottom() - 5))

        fw = b.width() * self.shown
        if fw > 0.5:
            fill = QRectF(b.left(), b.top(), max(fw, b.height()), b.height())
            grad = QLinearGradient(b.left(), 0, b.left() + max(fw, b.width() * 0.35), 0)
            grad.setColorAt(0, c0)
            grad.setColorAt(0.55, c1)
            grad.setColorAt(1, c2)
            pulse = 0.5 + 0.5 * math.sin(self._phase * 3.0) if self.state == "running" else 0.6
            # soft glow (stacked translucent outlines)
            for i in range(7, 0, -1):
                p.setOpacity((0.05 + 0.025 * pulse) * (1 - i / 8))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(grad)
                p.drawRoundedRect(fill.adjusted(-i * 2.2, -i * 2.0, i * 2.2, i * 2.0), rad + i * 2, rad + i * 2)
            p.setOpacity(1.0)
            path = QPainterPath()
            path.addRoundedRect(fill, rad, rad)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(grad)
            p.drawPath(path)
            p.save()
            p.setClipPath(path)
            # glossy top highlight
            hl = QLinearGradient(0, fill.top(), 0, fill.bottom())
            hl.setColorAt(0, alpha(theme.TEXT, 0.25))
            hl.setColorAt(0.5, alpha(theme.TEXT, 0.0))
            p.setBrush(hl)
            p.drawRect(fill)
            if self.state == "running":
                # moving diagonal stripes
                p.setPen(QPen(alpha(theme.TEXT, 0.09), 6))
                off = (self._phase * 34) % 22
                x = fill.left() - 40 + off
                while x < fill.right() + 20:
                    p.drawLine(QPointF(x, fill.bottom() + 4), QPointF(x + 14, fill.top() - 4))
                    x += 22
                # shimmer sweep
                span = fw + 260
                sx = fill.left() - 130 + (self._phase * 220) % span
                sh = QLinearGradient(sx - 90, 0, sx + 90, 0)
                sh.setColorAt(0, alpha(theme.TEXT, 0.0))
                sh.setColorAt(0.5, alpha(theme.TEXT, 0.38))
                sh.setColorAt(1, alpha(theme.TEXT, 0.0))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(sh)
                p.drawRect(QRectF(sx - 90, fill.top(), 180, fill.height()))
            elif self.state == "done":
                t = time.monotonic() - self._done_t
                if t < 1.4:                              # one celebratory sweep
                    sx = fill.left() + (fill.width() + 200) * (t / 1.4) - 100
                    sh = QLinearGradient(sx - 100, 0, sx + 100, 0)
                    sh.setColorAt(0, alpha(theme.TEXT, 0.0))
                    sh.setColorAt(0.5, alpha(theme.TEXT, 0.55))
                    sh.setColorAt(1, alpha(theme.TEXT, 0.0))
                    p.setBrush(sh)
                    p.drawRect(QRectF(sx - 100, fill.top(), 200, fill.height()))
            p.restore()

            # comet head
            if self.state == "running":
                hx, hy = b.left() + fw, b.center().y()
                rg = QRadialGradient(QPointF(hx, hy), 26)
                rg.setColorAt(0, alpha(theme.TEXT, 0.95))
                rg.setColorAt(0.18, alpha(c2, 0.75))
                rg.setColorAt(0.5, alpha(c2, 0.18 + 0.1 * pulse))
                rg.setColorAt(1, alpha(c2, 0.0))
                p.setBrush(rg)
                p.drawEllipse(QPointF(hx, hy), 26, 26)
                p.setBrush(theme.TEXT)
                p.drawEllipse(QPointF(hx - 2, hy), 3.2, 3.2)

        # sparks
        for q in self._parts:
            a = (1 - q.age / q.life)
            p.setBrush(alpha(q.color, 0.85 * a))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(q.x, q.y), q.size * (0.6 + 0.4 * a), q.size * (0.6 + 0.4 * a))

        # ---- caption under the bar
        if self.state == "running":
            p.setFont(theme.font(12))
            p.setPen(theme.DIM)
            p.drawText(QRectF(16, b.bottom() + 12, W - 32, 18), Qt.AlignmentFlag.AlignCenter,
                       "Your PC stays awake while Open Dubbing works. You can minimise this window.")
        p.end()


def format_eta(sec: Optional[float]) -> str:
    if sec is None:
        return "Estimating time…"
    if sec < 45:
        return "Less than a minute left"
    m = int(round(sec / 60))
    if m < 60:
        return f"About {m} min left"
    return f"About {m // 60} h {m % 60:02d} min left"


__all__ = ["DropZone", "Connector", "SaveToBar", "ActionButton", "PillButton", "StepBar", "GlowProgress",
           "format_eta"]
