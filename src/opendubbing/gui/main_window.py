"""The one and only window: original on the left, dub on the right, export folder, Start, progress."""
from __future__ import annotations

import os
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt, QThreadPool
from PySide6.QtGui import QCloseEvent, QColor, QFont, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QMessageBox, QSizePolicy, QVBoxLayout,
                               QWidget)

from .. import APP_NAME, __version__
from ..engine import JobOptions, JobResult, MediaInfo, ProgressUpdate, Tools, ToolsMissing
from . import icons, theme, winutil
from .widgets import ActionButton, Connector, DropZone, GlowProgress, SaveToBar
from .worker import JobThread, ProbeHub, ProbeTask


class _Header(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(64)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        icons.app_logo(p, QRectF(0, 8, 46, 46))
        p.setFont(theme.font(24, QFont.Weight.Bold))
        p.setPen(theme.TEXT)
        p.drawText(QRectF(62, 6, 400, 30), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, APP_NAME)
        p.setFont(theme.font(13))
        p.setPen(theme.MUTED)
        p.drawText(QRectF(62, 34, 800, 22), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   "Fills the missing parts of a dubbed video with the original audio")
        p.end()


class _Card(QWidget):
    """Rounded surface that holds the progress bar."""

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(theme.alpha(theme.BORDER, 0.8), 1))
        p.setBrush(theme.alpha(theme.SURFACE, 0.92))
        p.drawRoundedRect(r, 20, 20)
        p.end()


class MainWindow(QWidget):
    def __init__(self, tools: Optional[Tools] = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle(APP_NAME)
        self.setMinimumSize(860, 660)
        self.resize(1000, 720)
        self.setAutoFillBackground(False)

        self.tools: Optional[Tools] = tools
        self.tools_error = ""
        if self.tools is None:
            try:
                self.tools = Tools.discover()
            except ToolsMissing as e:
                self.tools_error = e.message
        self.info = {"orig": None, "dub": None}          # type: dict
        self._tickets = {"orig": 0, "dub": 0}
        self._folder_auto = True                         # folder follows the original until the user picks one
        self.job: Optional[JobThread] = None
        self.last_output = ""
        self.pool = QThreadPool.globalInstance()
        self.hub = ProbeHub(self)
        self.hub.done.connect(self._probed)
        self.hub.failed.connect(self._probe_failed)

        # -------------------------------------------------------------- widgets
        self.header = _Header()
        self.orig_zone = DropZone("Original video", "Full, uncut, with its own audio",
                                  theme.ORIGINAL_ACCENT, "film")
        self.dub_zone = DropZone("Dubbed video", "Any video with the dubbed audio", theme.DUB_ACCENT, "voice")
        self.save_bar = SaveToBar()
        self.button = ActionButton()
        self.progress = GlowProgress()
        self.result_link = QLabel()
        self.result_link.setTextFormat(Qt.TextFormat.RichText)
        self.result_link.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.result_link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.result_link.linkActivated.connect(self._reveal)
        self.result_link.setFixedHeight(22)      # space is always reserved so nothing jumps
        self.version_label = QLabel(f"v{__version__}")
        self.version_label.setStyleSheet(f"color: {theme.DIM.name()}; font-size: 11px;")

        # -------------------------------------------------------------- layout
        root = QVBoxLayout(self)
        root.setContentsMargins(36, 22, 36, 18)
        root.setSpacing(0)
        root.addWidget(self.header)
        root.addSpacing(18)

        zones = QHBoxLayout()
        zones.setSpacing(10)
        zones.addWidget(self.orig_zone, 1)
        zones.addWidget(Connector())
        zones.addWidget(self.dub_zone, 1)
        root.addLayout(zones, 1)
        root.addSpacing(20)

        save_row = QHBoxLayout()
        save_row.addStretch(1)
        save_row.addWidget(self.save_bar, 6)
        save_row.addStretch(1)
        root.addLayout(save_row)
        root.addSpacing(18)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        btn_row.addWidget(self.button)
        btn_row.addStretch(1)
        root.addLayout(btn_row)
        root.addSpacing(18)

        card = _Card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(14, 16, 14, 12)
        cl.setSpacing(2)
        cl.addWidget(self.progress)
        cl.addWidget(self.result_link)
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        root.addWidget(card)
        root.addSpacing(8)

        foot = QHBoxLayout()
        foot.addStretch(1)
        foot.addWidget(self.version_label)
        root.addLayout(foot)

        # -------------------------------------------------------------- signals
        self.orig_zone.fileSelected.connect(lambda p: self._choose("orig", p))
        self.dub_zone.fileSelected.connect(lambda p: self._choose("dub", p))
        self.orig_zone.cleared.connect(lambda: self._cleared("orig"))
        self.dub_zone.cleared.connect(lambda: self._cleared("dub"))
        self.save_bar.folderChanged.connect(self._folder_picked)
        self.button.clicked.connect(self._on_button)

        if self.tools_error:
            self.progress.reset("ffmpeg is missing – please reinstall Open Dubbing")
        self._refresh()

    # ================================================================ background
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), theme.BG)
        w, h = self.width(), self.height()
        for (cx, cy, rad, col, a) in ((0.12 * w, 0.05 * h, 0.55 * w, theme.CYAN, 0.10),
                                      (0.92 * w, 0.30 * h, 0.50 * w, theme.VIOLET, 0.11),
                                      (0.50 * w, 1.05 * h, 0.55 * w, theme.PINK, 0.06)):
            g = QRadialGradient(QPointF(cx, cy), rad)
            g.setColorAt(0, theme.alpha(col, a))
            g.setColorAt(1, theme.alpha(col, 0.0))
            p.fillRect(self.rect(), g)
        p.end()

    # ================================================================ files
    def _zone(self, which: str) -> DropZone:
        return self.orig_zone if which == "orig" else self.dub_zone

    def _choose(self, which: str, path: str):
        if self.running:
            return
        other = "dub" if which == "orig" else "orig"
        zone = self._zone(which)
        self._tickets[which] += 1
        self.info[which] = None
        zone.set_file(path)
        self._clear_result()
        other_path = self._zone(other).path
        if other_path and os.path.normcase(os.path.abspath(other_path)) == os.path.normcase(os.path.abspath(path)):
            zone.set_error("This is the same file as the other side")
            self._refresh()
            return
        if self.tools is None:
            zone.set_error("ffmpeg is missing")
            self._refresh()
            return
        zone.set_busy(True)
        self.pool.start(ProbeTask(self.tools, path, which, self._tickets[which], self.hub))
        if which == "orig" and self._folder_auto:
            self.save_bar.set_folder(os.path.dirname(path))
        self._refresh()

    def _probed(self, which: str, ticket: int, info: MediaInfo):
        if ticket != self._tickets[which]:
            return
        zone = self._zone(which)
        zone.set_busy(False)
        if not info.has_audio:
            zone.set_error("This video has no audio track")
        else:
            self.info[which] = info
            meta = info.describe()
            if which == "dub" and info.language_name:
                meta = f"{info.language_name} audio  ·  {meta}"
            zone.set_meta(meta)
        self._refresh()

    def _probe_failed(self, which: str, ticket: int, message: str):
        if ticket != self._tickets[which]:
            return
        zone = self._zone(which)
        zone.set_busy(False)
        zone.set_error(message)
        self._refresh()

    def _cleared(self, which: str):
        self._tickets[which] += 1
        self.info[which] = None
        if which == "orig" and self._folder_auto:
            self.save_bar.set_folder("")
        self._clear_result()
        self._refresh()

    def _folder_picked(self, folder: str):
        self._folder_auto = False
        self._clear_result()
        self._refresh()

    # ================================================================ state
    @property
    def running(self) -> bool:
        return self.job is not None

    def _ready(self) -> bool:
        return (self.tools is not None and self.orig_zone.ready and self.dub_zone.ready
                and self.info["orig"] is not None and self.info["dub"] is not None
                and bool(self.save_bar.folder))

    def _refresh(self):
        busy = self.running
        for z in (self.orig_zone, self.dub_zone):
            z.set_interactive(not busy)
        self.save_bar.set_interactive(not busy)
        if busy:
            return
        self.button.set_mode("start", "Start")
        self.button.setEnabled(self._ready())
        if self.progress.state == "idle":
            hint = ""
            if self.tools_error:
                hint = "ffmpeg is missing – please reinstall Open Dubbing"
            elif not self.orig_zone.path:
                hint = "Add the original video on the left"
            elif not self.dub_zone.path:
                hint = "Add the dubbed video on the right"
            elif not self.save_bar.folder:
                hint = "Choose where to save the result"
            elif self._ready():
                hint = "All set – press Start"
            self.progress.message = hint
            self.progress.update()

    def _clear_result(self):
        if not self.running and self.progress.state != "idle":
            self.progress.reset()
        self.result_link.setText("")

    # ================================================================ job
    def _on_button(self):
        if self.running:
            self._ask_cancel()
        elif self._ready():
            self._start()

    def _start(self):
        folder = self.save_bar.folder
        if not os.path.isdir(folder):
            QMessageBox.warning(self, APP_NAME, "The export folder doesn't exist any more. Please choose another one.")
            return
        opts = JobOptions(original=self.orig_zone.path, dub=self.dub_zone.path, output_dir=folder)
        self.job = JobThread(opts, self.tools, self)
        self.job.progressed.connect(self._on_progress)
        self.job.succeeded.connect(self._on_success)
        self.job.failed.connect(self._on_failed)
        self.job.cancelled.connect(self._on_cancelled)
        self.job.finished.connect(self._on_thread_finished)
        self.result_link.setText("")
        self.progress.start()
        self.button.set_mode("cancel", "Cancel")
        self._refresh()
        winutil.keep_awake(True)
        self.job.start()

    def _ask_cancel(self) -> bool:
        if not self.running:
            return True
        box = QMessageBox(QMessageBox.Icon.Question, APP_NAME, "Stop the current job?\n\nNothing will be saved.",
                          QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, self)
        box.button(QMessageBox.StandardButton.Yes).setText("Stop")
        box.button(QMessageBox.StandardButton.No).setText("Keep going")
        box.setDefaultButton(QMessageBox.StandardButton.No)
        if box.exec() != QMessageBox.StandardButton.Yes or not self.running:
            return False
        self.button.set_mode("busy", "Stopping…")
        self.job.cancel()
        return True

    def _on_progress(self, u: ProgressUpdate):
        self.progress.set_progress(u.fraction, u.stage, u.step, u.steps, u.eta_seconds)
        self.setWindowTitle(f"{int(u.fraction * 100)}%  ·  {APP_NAME}")

    def _on_success(self, r: JobResult):
        self.last_output = r.output_path
        name = os.path.basename(r.output_path)
        self.progress.finish(f"Saved as  {name}")
        link = theme.CYAN.name()
        self.result_link.setText(f'<a href="reveal" style="color:{link}; text-decoration:none; font-weight:600;">'
                                 f'Show in folder</a>')
        QApplication.alert(self)

    def _on_failed(self, message: str, details: str):
        self.progress.fail(message)
        box = QMessageBox(QMessageBox.Icon.Warning, APP_NAME, message, QMessageBox.StandardButton.Ok, self)
        if details:
            box.setDetailedText(details)
        QApplication.alert(self)
        box.exec()

    def _on_cancelled(self):
        self.progress.fail("Stopped. Nothing was saved.", cancelled=True)

    def _on_thread_finished(self):
        winutil.keep_awake(False)
        if self.job is not None:
            self.job.deleteLater()
        self.job = None
        self.setWindowTitle(APP_NAME)
        self._refresh()

    def _reveal(self, _=None):
        if self.last_output and os.path.exists(self.last_output):
            winutil.reveal_in_folder(self.last_output)

    # ================================================================ close
    def closeEvent(self, e: QCloseEvent):
        if self.running:
            if not self._ask_cancel():
                e.ignore()
                return
            if self.job is not None:
                self.job.wait(15000)
        winutil.keep_awake(False)
        e.accept()


def make_app_icon():
    """Window/taskbar icon drawn at several sizes so it stays crisp."""
    from PySide6.QtGui import QIcon, QPixmap
    icon = QIcon()
    for s in (16, 20, 24, 32, 40, 48, 64, 128, 256):
        pm = QPixmap(s, s)
        pm.fill(QColor(0, 0, 0, 0))
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        icons.app_logo(p, QRectF(0, 0, s, s))
        p.end()
        icon.addPixmap(pm)
    return icon
