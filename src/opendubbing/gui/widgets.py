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


# =============================================================================== DropZone
class DropZone(QWidget):
    """Big card: drop a video on it or click it to browse."""

    fileSelected = Signal(str)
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
        self._anim = _hover_anim(self, self._set_hover)
        self._spin = 0.0
        self._spin_timer = QTimer(self)
        self._spin_timer.setInterval(16)
        self._spin_timer.timeout.connect(self._tick)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumSize(280, 250)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAccessibleName(title)
        self.setToolTip("Drop a video here, or click to choose one")

    # ---------------------------------------------------------------- state
    def _set_hover(self, v: float) -> None:
        self._hover = v

    def _tick(self) -> None:
        self._spin = (self._spin + 6) % 360
        self.update()

    def set_interactive(self, on: bool) -> None:
        self._enabled = on
        self.setCursor(Qt.CursorShape.PointingHandCursor if on else Qt.CursorShape.ArrowCursor)
        self.update()

    def set_file(self, path: str) -> None:
        self.path, self.meta, self.error = path, "", ""
        self.update()

    def set_busy(self, on: bool) -> None:
        self.busy = on
        (self._spin_timer.start if on else self._spin_timer.stop)()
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
        if self._enabled:
            _animate(self._anim, self._hover, 1.0)
        super().enterEvent(e)

    def leaveEvent(self, e):
        _animate(self._anim, self._hover, 0.0)
        self._close_hover = False
        super().leaveEvent(e)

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
            self.update()
        else:
            e.ignore()

    def dragLeaveEvent(self, e):
        self._drag = False
        _animate(self._anim, self._hover, 0.0)
        self.update()

    def dropEvent(self, e):
        self._drag = False
        _animate(self._anim, self._hover, 0.0)
        files = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        files = [f for f in files if os.path.isfile(f)]
        if files:
            e.acceptProposedAction()
            self.fileSelected.emit(os.path.normpath(files[0]))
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
        if not self._enabled:
            pen.setColor(alpha(pen.color(), 0.45))
        p.setPen(pen)
        p.drawRoundedRect(r, rad, rad)

        # icon badge
        cx = r.center().x()
        top = r.top() + max(24.0, (r.height() - 214) / 2)
        badge = QRectF(cx - 36, top, 72, 72)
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
            text = "Drop video here  ·  or click to browse"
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
        p.end()


# =============================================================================== Connector
class Connector(QWidget):
    """Small round '+' between the two drop zones."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(36)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QPointF(self.width() / 2, self.height() / 2)
        r = QRectF(c.x() - 16, c.y() - 16, 32, 32)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, alpha(theme.CYAN, 0.35))
        g.setColorAt(1, alpha(theme.VIOLET, 0.35))
        p.setPen(QPen(g, 1.4))
        p.setBrush(theme.SURFACE_2)
        p.drawEllipse(r)
        icons.plus(p, r.adjusted(7, 7, -7, -7), theme.MUTED)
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
        d = QFileDialog.getExistingDirectory(self, "Choose where to save the finished video", self.folder or "")
        if d:
            self.folder = os.path.normpath(d)
            self.update()
            self.folderChanged.emit(self.folder)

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
        p.end()


# =============================================================================== Main button
class ActionButton(QAbstractButton):
    """The big Start / Cancel button."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.mode = "start"            # start | cancel | busy
        self._hover = 0.0
        self._anim = _hover_anim(self, self._set_hover)
        self._t0 = time.monotonic()
        self._pulse = QTimer(self)
        self._pulse.setInterval(33)
        self._pulse.timeout.connect(self.update)
        self.setFixedSize(236, 56)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setText("Start")

    def _set_hover(self, v):
        self._hover = v

    def set_mode(self, mode: str, text: str):
        self.mode = mode
        self.setText(text)
        self.setEnabled(mode != "busy")
        self.update()

    def changeEvent(self, e):
        super().changeEvent(e)
        if self.isEnabled() and self.mode == "start":
            self._pulse.start()
        else:
            self._pulse.stop()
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
        if self.mode == "start" and on:
            t = time.monotonic() - self._t0
            breathe = 0.5 + 0.5 * math.sin(t * 2.2)
            for i in range(4):
                p.setPen(QPen(alpha(theme.VIOLET, (0.10 + 0.08 * breathe + 0.1 * h) * (1 - i / 4)), 2))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(r.adjusted(-i * 1.5, -i * 1.5, i * 1.5, i * 1.5), rad + i * 1.5, rad + i * 1.5)
            g = QLinearGradient(r.topLeft(), r.topRight())
            shift = 0.12 * h
            g.setColorAt(0, theme.mix(theme.CYAN, theme.TEXT, shift))
            g.setColorAt(0.55, theme.mix(theme.VIOLET, theme.TEXT, shift))
            g.setColorAt(1, theme.mix(theme.PINK, theme.TEXT, shift))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(g)
            p.drawRoundedRect(r, rad, rad)
            if down:
                p.setBrush(alpha(theme.BG, 0.2))
                p.drawRoundedRect(r, rad, rad)
            fg = QColor("#0B0D16")
            ic_draw = icons.play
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


__all__ = ["DropZone", "Connector", "SaveToBar", "ActionButton", "GlowProgress", "format_eta"]
