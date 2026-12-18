"""Small vector icons drawn with QPainter (crisp at any DPI, no image files needed)."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen

from . import theme


def _pen(color: QColor, w: float) -> QPen:
    p = QPen(color, w)
    p.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return p


def film(p: QPainter, r: QRectF, color: QColor) -> None:
    """Film frame with sprocket holes and a play triangle."""
    w = r.width()
    body = QRectF(r.left() + w * 0.08, r.top() + w * 0.16, w * 0.84, w * 0.68)
    p.setPen(_pen(color, w * 0.07))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(body, w * 0.1, w * 0.1)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color)
    hole = w * 0.075
    for i in range(4):
        x = body.left() + body.width() * (0.17 + 0.22 * i) - hole / 2
        p.drawRoundedRect(QRectF(x, body.top() + w * 0.06, hole, hole), 1.5, 1.5)
        p.drawRoundedRect(QRectF(x, body.bottom() - w * 0.06 - hole, hole, hole), 1.5, 1.5)
    tri = QPainterPath()
    c = body.center()
    s = w * 0.13
    tri.moveTo(c.x() - s * 0.8, c.y() - s)
    tri.lineTo(c.x() + s * 1.1, c.y())
    tri.lineTo(c.x() - s * 0.8, c.y() + s)
    tri.closeSubpath()
    p.drawPath(tri)


def voice(p: QPainter, r: QRectF, color: QColor) -> None:
    """Speech bubble with a sound wave: 'the dubbed voice'."""
    w = r.width()
    bubble = QRectF(r.left() + w * 0.08, r.top() + w * 0.14, w * 0.84, w * 0.6)
    path = QPainterPath()
    path.addRoundedRect(bubble, w * 0.16, w * 0.16)
    tail = QPainterPath()
    tail.moveTo(bubble.left() + w * 0.2, bubble.bottom() - 1)
    tail.lineTo(bubble.left() + w * 0.16, bubble.bottom() + w * 0.16)
    tail.lineTo(bubble.left() + w * 0.38, bubble.bottom() - 1)
    path = path.united(tail)
    p.setPen(_pen(color, w * 0.07))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)
    p.setPen(_pen(color, w * 0.075))
    heights = [0.16, 0.32, 0.22, 0.36, 0.18]
    c = bubble.center()
    for i, h in enumerate(heights):
        x = c.x() + (i - 2) * w * 0.12
        p.drawLine(QPointF(x, c.y() - w * h / 2), QPointF(x, c.y() + w * h / 2))


def folder(p: QPainter, r: QRectF, color: QColor) -> None:
    w = r.width()
    path = QPainterPath()
    x0, y0, x1, y1 = r.left() + w * 0.1, r.top() + w * 0.22, r.right() - w * 0.1, r.bottom() - w * 0.18
    path.moveTo(x0, y0 + w * 0.06)
    path.quadTo(x0, y0, x0 + w * 0.06, y0)
    path.lineTo(x0 + w * 0.28, y0)
    path.lineTo(x0 + w * 0.36, y0 + w * 0.1)
    path.lineTo(x1 - w * 0.06, y0 + w * 0.1)
    path.quadTo(x1, y0 + w * 0.1, x1, y0 + w * 0.16)
    path.lineTo(x1, y1 - w * 0.06)
    path.quadTo(x1, y1, x1 - w * 0.06, y1)
    path.lineTo(x0 + w * 0.06, y1)
    path.quadTo(x0, y1, x0, y1 - w * 0.06)
    path.closeSubpath()
    p.setPen(_pen(color, w * 0.08))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)


def check(p: QPainter, r: QRectF, color: QColor, width: float = 0.0) -> None:
    w = r.width()
    p.setPen(_pen(color, width or w * 0.13))
    path = QPainterPath()
    path.moveTo(r.left() + w * 0.22, r.top() + w * 0.52)
    path.lineTo(r.left() + w * 0.42, r.top() + w * 0.72)
    path.lineTo(r.left() + w * 0.8, r.top() + w * 0.3)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)


def cross(p: QPainter, r: QRectF, color: QColor, width: float = 0.0) -> None:
    w = r.width()
    p.setPen(_pen(color, width or w * 0.12))
    m = w * 0.3
    p.drawLine(QPointF(r.left() + m, r.top() + m), QPointF(r.right() - m, r.bottom() - m))
    p.drawLine(QPointF(r.right() - m, r.top() + m), QPointF(r.left() + m, r.bottom() - m))


def play(p: QPainter, r: QRectF, color: QColor) -> None:
    w = r.width()
    tri = QPainterPath()
    tri.moveTo(r.left() + w * 0.28, r.top() + w * 0.18)
    tri.lineTo(r.left() + w * 0.84, r.top() + w * 0.5)
    tri.lineTo(r.left() + w * 0.28, r.top() + w * 0.82)
    tri.closeSubpath()
    p.setPen(_pen(color, w * 0.08))
    p.setBrush(color)
    p.drawPath(tri)


def stop(p: QPainter, r: QRectF, color: QColor) -> None:
    w = r.width()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color)
    p.drawRoundedRect(QRectF(r.left() + w * 0.24, r.top() + w * 0.24, w * 0.52, w * 0.52), w * 0.08, w * 0.08)


def plus(p: QPainter, r: QRectF, color: QColor) -> None:
    w = r.width()
    p.setPen(_pen(color, w * 0.11))
    c = r.center()
    p.drawLine(QPointF(c.x() - w * 0.25, c.y()), QPointF(c.x() + w * 0.25, c.y()))
    p.drawLine(QPointF(c.x(), c.y() - w * 0.25), QPointF(c.x(), c.y() + w * 0.25))


def swap(p: QPainter, r: QRectF, color: QColor) -> None:
    """Two opposite arrows: 'swap the two videos'."""
    w = r.width()
    p.setPen(_pen(color, w * 0.1))
    p.setBrush(Qt.BrushStyle.NoBrush)
    y1, y2 = r.top() + w * 0.34, r.top() + w * 0.66
    x0, x1 = r.left() + w * 0.12, r.right() - w * 0.12
    a = w * 0.16
    p.drawLine(QPointF(x0, y1), QPointF(x1, y1))
    p.drawLine(QPointF(x1 - a, y1 - a), QPointF(x1, y1))
    p.drawLine(QPointF(x1 - a, y1 + a), QPointF(x1, y1))
    p.drawLine(QPointF(x0, y2), QPointF(x1, y2))
    p.drawLine(QPointF(x0 + a, y2 - a), QPointF(x0, y2))
    p.drawLine(QPointF(x0 + a, y2 + a), QPointF(x0, y2))


def verify(p: QPainter, r: QRectF, color: QColor) -> None:
    """Shield with a tick: 'verify the result'."""
    w = r.width()
    path = QPainterPath()
    top, bot = r.top() + w * 0.1, r.top() + w * 0.92
    cx = r.center().x()
    path.moveTo(cx, top)
    path.lineTo(r.right() - w * 0.14, top + w * 0.14)
    path.lineTo(r.right() - w * 0.14, top + w * 0.46)
    path.quadTo(r.right() - w * 0.14, bot - w * 0.12, cx, bot)
    path.quadTo(r.left() + w * 0.14, bot - w * 0.12, r.left() + w * 0.14, top + w * 0.46)
    path.lineTo(r.left() + w * 0.14, top + w * 0.14)
    path.closeSubpath()
    p.setPen(_pen(color, w * 0.08))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)
    check(p, QRectF(r.left() + w * 0.1, r.top() + w * 0.06, w * 0.8, w * 0.8), color, w * 0.08)


def copy(p: QPainter, r: QRectF, color: QColor) -> None:
    """Two overlapping sheets: 'copy'."""
    w = r.width()
    p.setPen(_pen(color, w * 0.08))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(r.left() + w * 0.34, r.top() + w * 0.12, w * 0.5, w * 0.58), w * 0.08, w * 0.08)
    p.drawRoundedRect(QRectF(r.left() + w * 0.16, r.top() + w * 0.3, w * 0.5, w * 0.58), w * 0.08, w * 0.08)


def app_logo(p: QPainter, r: QRectF) -> None:
    """Rounded square with a waveform whose middle bars 'fill the gap' in a second colour."""
    w = r.width()
    bg = QLinearGradient(r.topLeft(), r.bottomRight())
    bg.setColorAt(0, QColor("#1B2140"))
    bg.setColorAt(1, QColor("#0E1022"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(bg)
    p.drawRoundedRect(r, w * 0.24, w * 0.24)
    ring = QLinearGradient(r.topLeft(), r.bottomRight())
    ring.setColorAt(0, theme.CYAN)
    ring.setColorAt(0.55, theme.VIOLET)
    ring.setColorAt(1, theme.PINK)
    pen = QPen(ring, max(1.0, w * 0.045))
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    inset = w * 0.03
    p.drawRoundedRect(r.adjusted(inset, inset, -inset, -inset), w * 0.21, w * 0.21)
    heights = [0.22, 0.42, 0.62, 0.36, 0.5, 0.3, 0.56, 0.4, 0.24]
    n = len(heights)
    bw = w * 0.055
    gap = (w * 0.66 - n * bw) / (n - 1)
    x = r.left() + w * 0.17
    cy = r.center().y()
    for i, h in enumerate(heights):
        col = theme.PINK if 3 <= i <= 5 else (theme.CYAN if i < 3 else theme.VIOLET)
        p.setBrush(col)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(x, cy - w * h / 2, bw, w * h), bw / 2, bw / 2)
        x += bw + gap
