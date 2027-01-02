"""The 'Verify' window: a score gauge, a strip showing where dub and original audio are used, one row per check."""
from __future__ import annotations

import os
from typing import Sequence, Tuple

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QFont, QGuiApplication, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QScrollArea, QStackedWidget, QToolTip,
                               QVBoxLayout, QWidget)

from ..engine.verify import FAIL, OK, SKIP, WARN, Check, Marker, VerifyReport, fmt_time
from . import icons, theme
from .widgets import PillButton

STATUS_COLOR = {OK: theme.GREEN, WARN: theme.AMBER, FAIL: theme.RED, SKIP: theme.DIM}


def _score_color(score: float):
    if score >= 85:
        return theme.GREEN
    if score >= 60:
        return theme.AMBER
    return theme.RED


# =============================================================================== gauge
class Gauge(QWidget):
    """Speedometer-style arc that fills up to the score when the report appears."""

    START, SWEEP = 210.0, -240.0          # degrees: from lower left, clockwise, to lower right

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(220, 170)
        self._v = 0.0
        self._score = 0
        self._label = ""
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(900)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._set)

    def _set(self, v):
        self._v = float(v)
        self.update()

    def set_score(self, score: int, label: str, animate: bool = True) -> None:
        self._score, self._label = int(score), label
        self._anim.stop()
        if animate:
            self._anim.setStartValue(0.0)
            self._anim.setEndValue(float(score))
            self._anim.start()
        else:
            self._v = float(score)
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        side = min(self.width(), self.height() * 1.2)
        r = QRectF((self.width() - side) / 2 + 16, 16, side - 32, side - 32)
        w = 16.0
        arc = r.adjusted(w / 2, w / 2, -w / 2, -w / 2)
        track = QPen(theme.SURFACE_3, w)
        track.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(track)
        p.drawArc(arc, int(self.START * 16), int(self.SWEEP * 16))
        col = _score_color(self._v)
        if self._v > 0.5:
            pen = QPen(col, w)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawArc(arc, int(self.START * 16), int(self.SWEEP * 16 * self._v / 100.0))
        c = r.center()
        p.setPen(theme.TEXT)
        p.setFont(theme.font(40, QFont.Weight.Bold))
        p.drawText(QRectF(c.x() - 70, c.y() - 34, 140, 52), Qt.AlignmentFlag.AlignCenter, str(int(round(self._v))))
        p.setPen(theme.MUTED)
        p.setFont(theme.font(12))
        p.drawText(QRectF(c.x() - 70, c.y() + 16, 140, 18), Qt.AlignmentFlag.AlignCenter, "out of 100")
        p.setPen(col)
        p.setFont(theme.font(14, QFont.Weight.DemiBold))
        p.drawText(QRectF(0, self.height() - 34, self.width(), 24), Qt.AlignmentFlag.AlignCenter, self._label)
        p.end()


# =============================================================================== result strip
class ResultStrip(QWidget):
    """The whole film as one bar: violet = dub audio, cyan = original audio. Ticks mark places to look at."""

    def __init__(self, vmap: Sequence[Tuple[float, float, str]], markers: Sequence[Marker], total: float,
                 parent=None):
        super().__init__(parent)
        self.vmap, self.markers, self.total = list(vmap), list(markers), max(total, 1.0)
        self.setFixedHeight(78)
        self.setMouseTracking(True)

    def _track(self) -> QRectF:
        return QRectF(0, 22, self.width(), 24)

    def _x(self, t: float) -> float:
        return self.width() * min(1.0, max(0.0, t / self.total))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        tr = self._track()
        clip = QPainterPath()
        clip.addRoundedRect(tr, 12, 12)
        p.save()
        p.setClipPath(clip)
        p.fillRect(tr, theme.SURFACE_3)
        p.setPen(Qt.PenStyle.NoPen)
        for a, b, kind in self.vmap:
            col = theme.VIOLET if kind == "dub" else theme.CYAN
            g = QLinearGradient(0, tr.top(), 0, tr.bottom())
            g.setColorAt(0, theme.alpha(theme.mix(col, theme.TEXT, 0.15), 0.95))
            g.setColorAt(1, theme.alpha(col, 0.8))
            p.setBrush(g)
            p.drawRect(QRectF(self._x(a), tr.top(), max(1.0, self._x(b) - self._x(a)), tr.height()))
        p.restore()
        for m in self.markers:
            x = self._x(m.time)
            col = theme.RED if m.level == "fail" else theme.AMBER
            p.setPen(QPen(col, 2))
            p.drawLine(QPointF(x, tr.top() - 8), QPointF(x, tr.bottom() + 6))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawEllipse(QPointF(x, tr.top() - 10), 3.5, 3.5)
        p.setFont(theme.font(11))
        p.setPen(theme.DIM)
        p.drawText(QRectF(0, tr.bottom() + 8, 80, 16), Qt.AlignmentFlag.AlignLeft, "0:00")
        p.drawText(QRectF(self.width() - 80, tr.bottom() + 8, 80, 16), Qt.AlignmentFlag.AlignRight,
                   fmt_time(self.total))
        if self.vmap:                                        # legend in the middle
            x = self.width() / 2 - 70
            for label, col in (("Dub", theme.VIOLET), ("Original", theme.CYAN)):
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(col)
                p.drawEllipse(QPointF(x + 5, tr.bottom() + 16), 4, 4)
                p.setPen(theme.MUTED)
                p.drawText(QRectF(x + 14, tr.bottom() + 8, 70, 16), Qt.AlignmentFlag.AlignLeft, label)
                x += 70
        p.end()

    def mouseMoveEvent(self, e):
        best = None
        for m in self.markers:
            d = abs(self._x(m.time) - e.position().x())
            if d <= 7 and (best is None or d < best[0]):
                best = (d, m)
        if best:
            QToolTip.showText(e.globalPosition().toPoint(), f"{fmt_time(best[1].time)}  {best[1].text}", self)
        else:
            QToolTip.hideText()
        super().mouseMoveEvent(e)


# =============================================================================== small pieces
class _MiniBar(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(12)
        self.value = 0.0

    def set_value(self, v: float) -> None:
        self.value = min(1.0, max(0.0, v))
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.SURFACE_3)
        p.drawRoundedRect(r, 6, 6)
        w = max(12.0, r.width() * self.value)
        g = QLinearGradient(0, 0, r.width(), 0)
        g.setColorAt(0, theme.CYAN)
        g.setColorAt(0.55, theme.VIOLET)
        g.setColorAt(1, theme.PINK)
        p.setBrush(g)
        p.drawRoundedRect(QRectF(0, 0, w, r.height()), 6, 6)
        p.end()


class _Dot(QWidget):
    """Round status badge: tick, exclamation mark, cross or dash."""

    def __init__(self, status: str, parent=None):
        super().__init__(parent)
        self.status = status
        self.setFixedSize(28, 28)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        col = STATUS_COLOR[self.status]
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(theme.alpha(col, 0.55), 1.4))
        p.setBrush(theme.alpha(col, 0.16))
        p.drawEllipse(r)
        if self.status == OK:
            icons.check(p, r, col, 2.4)
        elif self.status == FAIL:
            icons.cross(p, r, col, 2.4)
        elif self.status == WARN:
            p.setPen(QPen(col, 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            c = r.center()
            p.drawLine(QPointF(c.x(), c.y() - 6), QPointF(c.x(), c.y() + 1.5))
            p.drawPoint(QPointF(c.x(), c.y() + 6))
        else:
            p.setPen(QPen(col, 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            c = r.center()
            p.drawLine(QPointF(c.x() - 5, c.y()), QPointF(c.x() + 5, c.y()))
        p.end()


class _CheckRow(QFrame):
    def __init__(self, check: Check, parent=None):
        super().__init__(parent)
        col = STATUS_COLOR[check.status]
        self.setObjectName("row")
        self.setStyleSheet(f"#row {{ background: {theme.SURFACE_2.name()}; border: 1px solid "
                           f"{theme.BORDER.name()}; border-radius: 14px; }}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 12, 16, 12)
        lay.setSpacing(12)
        lay.addWidget(_Dot(check.status), 0, Qt.AlignmentFlag.AlignTop)
        box = QVBoxLayout()
        box.setSpacing(3)
        title = QLabel(check.title)
        title.setStyleSheet(f"color: {theme.TEXT.name()}; font-size: 14px; font-weight: 600; background: transparent;")
        summary = QLabel(check.summary)
        summary.setWordWrap(True)
        summary.setStyleSheet(f"color: {theme.mix(col, theme.TEXT, 0.55).name()}; font-size: 12.5px; "
                              "background: transparent;")
        box.addWidget(title)
        box.addWidget(summary)
        if check.details:
            det = QLabel("\n".join(check.details))
            det.setWordWrap(True)
            det.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            det.setStyleSheet(f"color: {theme.MUTED.name()}; font-size: 11.5px; background: transparent;")
            box.addWidget(det)
        lay.addLayout(box, 1)


# =============================================================================== the window
class ReportDialog(QDialog):
    """Opens in a 'working' state with a progress bar, then shows the report. Closing it while the check is
    still running asks the owner of the window to stop the check (``cancelRequested``)."""

    cancelRequested = Signal()

    def __init__(self, path: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Verify  ·  {os.path.basename(path)}")
        self.setMinimumSize(620, 540)
        self.resize(700, 700)
        self.report = None                                   # type: VerifyReport | None
        self._working = True

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 22)
        root.setSpacing(14)
        self.title = QLabel("Checking your video")
        self.title.setStyleSheet(f"color: {theme.TEXT.name()}; font-size: 22px; font-weight: 700;")
        self.subtitle = QLabel(os.path.basename(path))
        self.subtitle.setStyleSheet(f"color: {theme.MUTED.name()}; font-size: 12.5px;")
        root.addWidget(self.title)
        root.addWidget(self.subtitle)

        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)

        # page 0: working
        work = QWidget()
        wl = QVBoxLayout(work)
        wl.setContentsMargins(0, 40, 0, 0)
        wl.setSpacing(12)
        self.stage = QLabel("Reading the file")
        self.stage.setStyleSheet(f"color: {theme.TEXT.name()}; font-size: 14px;")
        self.bar = _MiniBar()
        self.hint = QLabel("Looking at the file, the picture and the sound. Nothing is saved or changed.")
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet(f"color: {theme.DIM.name()}; font-size: 12px;")
        wl.addWidget(self.stage)
        wl.addWidget(self.bar)
        wl.addWidget(self.hint)
        wl.addStretch(1)
        self.stack.addWidget(work)

        # page 1: result (filled by set_report)
        self.result_page = QWidget()
        self.result_layout = QVBoxLayout(self.result_page)
        self.result_layout.setContentsMargins(0, 0, 0, 0)
        self.result_layout.setSpacing(14)
        self.stack.addWidget(self.result_page)

        # buttons
        row = QHBoxLayout()
        row.setSpacing(12)
        self.note = QLabel("")
        self.note.setStyleSheet(f"color: {theme.GREEN.name()}; font-size: 12px;")
        self.copy_btn = PillButton("Copy report", icons.copy, theme.CYAN)
        self.close_btn = PillButton("Close", icons.cross, theme.MUTED)
        self.copy_btn.setVisible(False)
        self.copy_btn.clicked.connect(self._copy)
        self.close_btn.clicked.connect(self.close)
        row.addWidget(self.note)
        row.addStretch(1)
        row.addWidget(self.copy_btn)
        row.addWidget(self.close_btn)
        root.addLayout(row)

    # ----------------------------------------------------------------- state
    def set_progress(self, fraction: float, label: str) -> None:
        self.bar.set_value(fraction)
        self.stage.setText(label)

    def set_failed(self, message: str) -> None:
        self._working = False
        self.title.setText("The check could not finish")
        self.stage.setText(message)
        self.stage.setWordWrap(True)
        self.hint.setText("")
        self.bar.setVisible(False)

    def set_report(self, report: VerifyReport) -> None:
        self._working = False
        self.report = report
        self.title.setText(report.headline)
        mode = "every frame" if report.deep else "the key frames"
        self.subtitle.setText(f"{os.path.basename(report.path)}  ·  picture checked on {mode}  ·  "
                              f"took {report.elapsed:.0f} s")
        lay = self.result_layout
        while lay.count():
            it = lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()

        top = QHBoxLayout()
        top.setSpacing(24)
        gauge = Gauge()
        gauge.set_score(report.score, report.headline)
        top.addWidget(gauge)
        col = QVBoxLayout()
        col.setSpacing(6)
        col.addStretch(1)
        counts = {s: sum(1 for c in report.checks if c.status == s) for s in (OK, WARN, FAIL, SKIP)}
        line = QLabel(f"{counts[OK]} passed  ·  {counts[WARN]} to look at  ·  {counts[FAIL]} failed  ·  "
                      f"{counts[SKIP]} not measured")
        line.setWordWrap(True)
        line.setStyleSheet(f"color: {theme.TEXT.name()}; font-size: 13.5px;")
        note = QLabel("The sync figure is an estimate from music and effects timing. It does not look at the lips.")
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {theme.DIM.name()}; font-size: 11.5px;")
        col.addWidget(line)
        col.addWidget(note)
        col.addStretch(1)
        top.addLayout(col, 1)
        lay.addLayout(top)

        if report.map or report.markers:
            lay.addWidget(ResultStrip(report.map, report.markers, report.duration))

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; } "
                             "QScrollArea > QWidget > QWidget { background: transparent; } "
                             f"QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }} "
                             f"QScrollBar::handle:vertical {{ background: {theme.BORDER.name()}; border-radius: 4px; "
                             "min-height: 30px; } QScrollBar::add-line, QScrollBar::sub-line { height: 0; }")
        inner = QWidget()
        il = QVBoxLayout(inner)
        il.setContentsMargins(0, 0, 6, 0)
        il.setSpacing(10)
        for c in report.checks:
            il.addWidget(_CheckRow(c))
        if report.markers:
            head = QLabel("Places to look at")
            head.setStyleSheet(f"color: {theme.TEXT.name()}; font-size: 14px; font-weight: 600; margin-top: 6px;")
            il.addWidget(head)
            for m in report.markers[:14]:
                t = QLabel(f"{fmt_time(m.time)}   {m.text}")
                t.setStyleSheet(f"color: {theme.MUTED.name()}; font-size: 12px;")
                il.addWidget(t)
            if len(report.markers) > 14:
                more = QLabel(f"… and {len(report.markers) - 14} more (see Copy report)")
                more.setStyleSheet(f"color: {theme.DIM.name()}; font-size: 12px;")
                il.addWidget(more)
        il.addStretch(1)
        scroll.setWidget(inner)
        lay.addWidget(scroll, 1)

        self.copy_btn.setVisible(True)
        self.stack.setCurrentIndex(1)

    # ----------------------------------------------------------------- actions
    def _copy(self) -> None:
        if self.report is None:
            return
        QGuiApplication.clipboard().setText(self.report.to_text())
        self.note.setText("Report copied")
        QTimer.singleShot(2200, lambda: self.note.setText(""))

    def done(self, result: int) -> None:
        """Every way of closing the window (button, Esc, title bar) ends here."""
        if self._working:
            self._working = False
            self.cancelRequested.emit()
        super().done(result)

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), theme.BG)
        p.end()
