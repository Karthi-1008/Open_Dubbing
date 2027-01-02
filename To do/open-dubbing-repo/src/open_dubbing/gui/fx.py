"""A short confetti burst for the moment a job finishes. Purely decorative, click-through, over in about two seconds."""
from __future__ import annotations

import math
import random
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

from . import theme

_COLORS = (theme.CYAN, theme.VIOLET, theme.PINK, theme.GREEN, theme.AMBER)


class _Piece:
    __slots__ = ("x", "y", "vx", "vy", "w", "h", "rot", "spin", "color")

    def __init__(self, x: float, y: float, rng: random.Random):
        ang = rng.uniform(math.radians(210), math.radians(330))          # fan upwards
        speed = rng.uniform(260, 780)
        self.x, self.y = x, y
        self.vx, self.vy = math.cos(ang) * speed, math.sin(ang) * speed
        self.w, self.h = rng.uniform(6, 11), rng.uniform(3, 6)
        self.rot, self.spin = rng.uniform(0, 360), rng.uniform(-420, 420)
        self.color = QColor(rng.choice(_COLORS))


class Confetti(QWidget):
    """Transparent overlay. ``burst(origin)`` throws confetti from a point (in the parent's coordinates)."""

    DURATION = 2.2
    GRAVITY = 1250.0

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._pieces: list = []
        self._t0 = 0.0
        self._last = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)
        self.hide()

    def burst(self, origin: QPointF, count: int = 110) -> None:
        par = self.parentWidget()
        if par is None:
            return
        self.setGeometry(par.rect())
        rng = random.Random()
        self._pieces = [_Piece(origin.x(), origin.y(), rng) for _ in range(count)]
        self._t0 = self._last = time.monotonic()
        self.raise_()
        self.show()
        self._timer.start()

    def _tick(self) -> None:
        now = time.monotonic()
        dt = min(0.05, now - self._last)
        self._last = now
        for p in self._pieces:
            p.vy += self.GRAVITY * dt
            p.vx *= 1.0 - 0.9 * dt                    # air drag
            p.x += p.vx * dt
            p.y += p.vy * dt
            p.rot += p.spin * dt
        if now - self._t0 >= self.DURATION:
            self._timer.stop()
            self._pieces = []
            self.hide()
            return
        self.update()

    def paintEvent(self, _):
        if not self._pieces:
            return
        fade = max(0.0, min(1.0, (self.DURATION - (time.monotonic() - self._t0)) / 0.7))
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        for c in self._pieces:
            col = QColor(c.color)
            col.setAlphaF(fade)
            p.save()
            p.translate(c.x, c.y)
            p.rotate(c.rot)
            p.setBrush(col)
            p.drawRoundedRect(QRectF(-c.w / 2, -c.h / 2, c.w, c.h), 1.5, 1.5)
            p.restore()
        p.end()
