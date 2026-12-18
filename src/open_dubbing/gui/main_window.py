"""The one and only window: original on the left, dub on the right, export folder, Start, progress."""
from __future__ import annotations

import os
from typing import List, Optional

from PySide6.QtCore import QEasingCurve, QPointF, QPropertyAnimation, QRectF, Qt, QThreadPool, QTimer, QUrl
from PySide6.QtGui import (QCloseEvent, QColor, QDesktopServices, QFont, QKeySequence, QPainter, QPen,
                           QRadialGradient, QShortcut)
from PySide6.QtWidgets import (QApplication, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton,
                               QSizePolicy, QVBoxLayout, QWidget)

from .. import APP_NAME, __version__
from ..engine import VIDEO_EXTENSIONS, JobOptions, JobResult, MediaInfo, ProgressUpdate, Tools, ToolsMissing
from . import icons, theme, winutil
from .fx import Confetti
from .report import ReportDialog
from .widgets import ActionButton, Connector, DropZone, GlowProgress, PillButton, SaveToBar, StepBar
from .worker import JobThread, ProbeHub, ProbeTask, VerifyThread


class _Header(QWidget):
    """Logo, name and tagline on the left; the three-step indicator on the right."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(64)
        self.steps = StepBar()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addStretch(1)
        lay.addWidget(self.steps, 0, Qt.AlignmentFlag.AlignVCenter)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        icons.app_logo(p, QRectF(0, 8, 46, 46))
        p.setFont(theme.font(24, QFont.Weight.Bold))
        p.setPen(theme.TEXT)
        p.drawText(QRectF(62, 6, 360, 30), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, APP_NAME)
        p.setFont(theme.font(13))
        p.setPen(theme.MUTED)
        p.drawText(QRectF(62, 34, 360, 22), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   "Fill a dub's gaps with the original audio")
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
        self.setMinimumSize(900, 700)
        self.resize(1020, 740)
        self.setAutoFillBackground(False)
        self.setAcceptDrops(True)                    # dropping anywhere on the window works too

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
        self._faded_in = False
        self.job: Optional[JobThread] = None
        self.last_output = ""
        self._last_result: Optional[JobResult] = None
        self._last_original = ""
        self.vthread: Optional[VerifyThread] = None
        self.report_dialog: Optional[ReportDialog] = None
        self.pool = QThreadPool.globalInstance()
        self.hub = ProbeHub(self)
        self.hub.done.connect(self._probed)
        self.hub.failed.connect(self._probe_failed)

        # -------------------------------------------------------------- widgets
        self.header = _Header()
        self.orig_zone = DropZone("Original video", "Full, uncut, with its own audio",
                                  theme.ORIGINAL_ACCENT, "film")
        self.dub_zone = DropZone("Dubbed video", "Any video with the dubbed audio", theme.DUB_ACCENT, "voice")
        self.swap_btn = Connector()
        self.save_bar = SaveToBar()
        self.button = ActionButton()
        self.play_btn = PillButton("Play", icons.play, theme.GREEN)
        self.verify_btn = PillButton("Verify", icons.verify, theme.PINK)
        self.copy_btn = PillButton("Copy", icons.copy, theme.VIOLET)
        self.new_btn = PillButton("New", icons.plus, theme.CYAN)
        self._result_btns = (self.play_btn, self.verify_btn, self.copy_btn, self.new_btn)
        w = max(b.width() for b in self._result_btns)            # same width: the main button stays centred
        for b in self._result_btns:
            b.setFixedWidth(w)
            b.setVisible(False)
        self.play_btn.setToolTip("Play the finished video in your default player")
        self.verify_btn.setToolTip("Check the finished video: file, picture, sound and an estimate of the sync "
                                   "(Ctrl+Shift+V)")
        self.copy_btn.setToolTip("Copy the path of the finished video")
        self.new_btn.setToolTip("Start another video")
        self.check_link = QPushButton("Check a video…")
        self.check_link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.check_link.setFlat(True)
        self.check_link.setToolTip("Check any video: file, picture and sound.\n"
                                   "If the original is in the left box it is used to estimate the sync.")
        self.check_link.setStyleSheet(
            f"QPushButton {{ color: {theme.MUTED.name()}; font-size: 11px; border: none; padding: 2px 8px; "
            f"background: transparent; }} QPushButton:hover {{ color: {theme.TEXT.name()}; }} "
            f"QPushButton:focus {{ color: {theme.CYAN.name()}; }}")
        self._confetti = Confetti(self)
        self.progress = GlowProgress()
        self.privacy_label = QLabel("Works offline  ·  your videos never leave this PC")
        self.privacy_label.setStyleSheet(f"color: {theme.DIM.name()}; font-size: 11px;")
        self.version_label = QLabel(f"v{__version__}")
        self.version_label.setStyleSheet(f"color: {theme.DIM.name()}; font-size: 11px;")
        self.orig_zone.setToolTip("The complete, uncut video with its own audio.\nDrop it here, or click to choose.")
        self.dub_zone.setToolTip("The dubbed video: any video with the dubbed audio track.\n"
                                 "Drop it here, or click to choose.")
        self.button.setToolTip("Start (Ctrl+Enter)")

        # -------------------------------------------------------------- layout
        root = QVBoxLayout(self)
        root.setContentsMargins(36, 22, 36, 16)
        root.setSpacing(0)
        root.addWidget(self.header)
        root.addSpacing(16)

        zones = QHBoxLayout()
        zones.setSpacing(8)
        zones.addWidget(self.orig_zone, 1)
        zones.addWidget(self.swap_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        zones.addWidget(self.dub_zone, 1)
        root.addLayout(zones, 1)
        root.addSpacing(18)

        save_row = QHBoxLayout()
        save_row.addStretch(1)
        save_row.addWidget(self.save_bar, 6)
        save_row.addStretch(1)
        root.addLayout(save_row)
        root.addSpacing(16)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(14)
        btn_row.addStretch(1)
        btn_row.addWidget(self.play_btn)
        btn_row.addWidget(self.verify_btn)
        btn_row.addWidget(self.button)
        btn_row.addWidget(self.copy_btn)
        btn_row.addWidget(self.new_btn)
        btn_row.addStretch(1)
        root.addLayout(btn_row)
        root.addSpacing(16)

        card = _Card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(14, 16, 14, 12)
        cl.setSpacing(0)
        cl.addWidget(self.progress)
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        root.addWidget(card)
        root.addSpacing(8)

        foot = QHBoxLayout()
        foot.addWidget(self.privacy_label)
        foot.addStretch(1)
        foot.addWidget(self.check_link)
        foot.addWidget(self.version_label)
        root.addLayout(foot)

        # -------------------------------------------------------------- signals
        self.orig_zone.fileSelected.connect(lambda p: self._choose("orig", p))
        self.dub_zone.fileSelected.connect(lambda p: self._choose("dub", p))
        self.orig_zone.filesDropped.connect(self._assign_files)
        self.dub_zone.filesDropped.connect(self._assign_files)
        self.orig_zone.cleared.connect(lambda: self._cleared("orig"))
        self.dub_zone.cleared.connect(lambda: self._cleared("dub"))
        self.swap_btn.clicked.connect(self._swap)
        self.save_bar.folderChanged.connect(self._folder_picked)
        self.button.clicked.connect(self._on_button)
        self.play_btn.clicked.connect(self._play)
        self.verify_btn.clicked.connect(self._verify_result)
        self.copy_btn.clicked.connect(self._copy_path)
        self.new_btn.clicked.connect(self._new_job)
        self.check_link.clicked.connect(self._check_any)

        # keyboard shortcuts: Ctrl+O adds the next missing video, Ctrl+Enter starts, Esc stops
        for seq, fn in (("Ctrl+O", self._browse_next), ("Ctrl+Return", self._shortcut_start),
                        ("Ctrl+Enter", self._shortcut_start), ("Esc", self._shortcut_stop),
                        ("Ctrl+Shift+V", self._shortcut_verify)):
            sc = QShortcut(QKeySequence(seq), self)
            sc.activated.connect(fn)

        if self.tools_error:
            self.progress.reset("ffmpeg is missing – please reinstall Open Dubbing")
        self._refresh()

    # ================================================================ look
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

    def showEvent(self, e):
        super().showEvent(e)
        if not self._faded_in:                       # one gentle fade-in when the window first appears
            self._faded_in = True
            self.setWindowOpacity(0.0)
            self._fade = QPropertyAnimation(self, b"windowOpacity", self)
            self._fade.setDuration(320)
            self._fade.setStartValue(0.0)
            self._fade.setEndValue(1.0)
            self._fade.setEasingCurve(QEasingCurve.Type.OutCubic)
            self._fade.start()

    # ================================================================ drag & drop anywhere
    def dragEnterEvent(self, e):
        md = e.mimeData()
        if not self.running and md.hasUrls() and any(u.isLocalFile() for u in md.urls()):
            e.acceptProposedAction()
        else:
            e.ignore()

    def dropEvent(self, e):
        files = [os.path.normpath(u.toLocalFile()) for u in e.mimeData().urls() if u.isLocalFile()]
        files = [f for f in files if os.path.isfile(f)]
        if files:
            e.acceptProposedAction()
            self._assign_files(files)

    def _assign_files(self, files: List[str]):
        """Files dropped on the window (or several on one box): two files are sorted so the larger one is
        the original (the uncut video is almost always bigger); one file goes to the next empty box."""
        if self.running or not files:
            return
        if len(files) >= 2:
            a, b = files[0], files[1]
            try:
                if os.path.getsize(b) > os.path.getsize(a):
                    a, b = b, a
            except OSError:
                pass
            self._choose("orig", a)
            self._choose("dub", b)
        else:
            which = "orig" if not self.orig_zone.path else ("dub" if not self.dub_zone.path else "orig")
            self._choose(which, files[0])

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

    def _swap(self):
        """Exchange the two videos (the round button between the boxes)."""
        if self.running:
            return
        a, b = self.orig_zone.path, self.dub_zone.path
        if not a and not b:
            return
        for which in ("orig", "dub"):
            self._tickets[which] += 1
            self.info[which] = None
            self._zone(which).clear()
        if self._folder_auto:
            self.save_bar.set_folder("")
        self._clear_result()
        if b:
            self._choose("orig", b)
        if a:
            self._choose("dub", a)
        self._refresh()

    def _new_job(self):
        """'New video': empty both boxes for the next film (the export folder stays if it was chosen)."""
        if self.running:
            return
        for which in ("orig", "dub"):
            self._tickets[which] += 1
            self.info[which] = None
            self._zone(which).clear()
        if self._folder_auto:
            self.save_bar.set_folder("")
        self.last_output = ""
        self._last_result = None
        self.progress.reset()
        self._refresh()

    # ================================================================ state
    @property
    def running(self) -> bool:
        return self.job is not None

    def _ready(self) -> bool:
        return (self.tools is not None and self.orig_zone.ready and self.dub_zone.ready
                and self.info["orig"] is not None and self.info["dub"] is not None
                and bool(self.save_bar.folder))

    def _step_levels(self) -> List[int]:
        """For the three-step indicator: 2 = done, 1 = the step to do next, 0 = later."""
        if self.running:
            return [2, 2, 1]
        if self.progress.state == "done":
            return [2, 2, 2]
        lv = [2 if self.orig_zone.ready else 0, 2 if self.dub_zone.ready else 0, 0]
        for i in range(3):
            if lv[i] == 0:
                lv[i] = 1
                break
        return lv

    def _set_result_actions(self, on: bool):
        for b in self._result_btns:
            b.setVisible(on)

    def _refresh(self):
        busy = self.running
        self.header.steps.set_levels(self._step_levels())
        for z in (self.orig_zone, self.dub_zone):
            z.set_interactive(not busy)
        self.swap_btn.set_interactive(not busy)
        self.save_bar.set_interactive(not busy)
        self.check_link.setEnabled(not busy and self.vthread is None)
        if busy:
            return
        if self.progress.state == "done" and self.last_output:
            self.button.set_mode("done", "Show in folder")
            self.button.setToolTip("Open the folder with the finished video")
            self._set_result_actions(True)
            return
        self._set_result_actions(False)
        self.button.set_mode("start", "Start")
        self.button.setToolTip("Start (Ctrl+Enter)")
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

    # ================================================================ keyboard
    def _browse_next(self):
        if self.running:
            return
        if not self.orig_zone.path:
            self.orig_zone.browse()
        elif not self.dub_zone.path:
            self.dub_zone.browse()
        else:
            self.orig_zone.browse()

    def _shortcut_start(self):
        if not self.running and self.button.mode == "start" and self._ready():
            self._start()

    def _shortcut_stop(self):
        if self.running:
            self._ask_cancel()

    def _shortcut_verify(self):
        if self.running:
            return
        if self.last_output and self.progress.state == "done":
            self._verify_result()
        else:
            self._check_any()

    # ================================================================ job
    def _on_button(self):
        if self.running:
            self._ask_cancel()
        elif self.button.mode == "done":
            self._reveal()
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
        self._set_result_actions(False)
        self.progress.start()
        self.button.set_mode("cancel", "Cancel")
        self.button.setToolTip("Stop (Esc)")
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
        self._last_result = r
        self._last_original = self.orig_zone.path
        self.progress.finish(f"Saved as  {os.path.basename(r.output_path)}")
        QApplication.alert(self)
        c = self.button.mapTo(self, self.button.rect().center())
        self._confetti.burst(QPointF(c))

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

    def _play(self):
        if self.last_output and os.path.exists(self.last_output):
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.last_output))

    def _copy_path(self):
        if self.last_output:
            QApplication.clipboard().setText(os.path.normpath(self.last_output))
            self.copy_btn.setText("Copied")
            QTimer.singleShot(1600, lambda: self.copy_btn.setText("Copy"))

    # ================================================================ verify
    def _verify_result(self):
        """'Verify' after a job: checks the finished video, using the job's own alignment for the sync estimate."""
        if self.running or not self.last_output or not os.path.exists(self.last_output):
            return
        ref = self._last_original if self._last_original and os.path.isfile(self._last_original) else ""
        self._run_verify(self.last_output, ref, self._last_result.alignment if self._last_result else None)

    def _check_any(self):
        """'Check a video…': verify any video file. The original in the left box, if any, serves as reference."""
        if self.running or self.tools is None:
            return
        pattern = " ".join("*" + x for x in VIDEO_EXTENSIONS)
        start = self.save_bar.folder or (os.path.dirname(self.orig_zone.path) if self.orig_zone.path else "")
        path, _ = QFileDialog.getOpenFileName(self, "Choose the video to check", start,
                                              f"Videos ({pattern});;All files (*)")
        if not path:
            return
        path = os.path.normpath(path)
        ref = self.orig_zone.path if self.orig_zone.ready and self.orig_zone.path else ""
        if ref and os.path.normcase(os.path.abspath(ref)) == os.path.normcase(os.path.abspath(path)):
            ref = ""
        self._run_verify(path, ref, None)

    def _run_verify(self, path: str, reference: str, alignment):
        if self.tools is None or self.vthread is not None:
            return
        dlg = ReportDialog(path, self)
        th = VerifyThread(self.tools, path, reference, alignment, parent=self)
        th.progressed.connect(dlg.set_progress)
        th.succeeded.connect(dlg.set_report)
        th.failed.connect(dlg.set_failed)
        dlg.cancelRequested.connect(th.cancel)
        th.finished.connect(self._verify_finished)
        self.vthread, self.report_dialog = th, dlg
        self.verify_btn.setEnabled(False)
        self.check_link.setEnabled(False)
        winutil.keep_awake(True)
        th.start()
        dlg.show()

    def _verify_finished(self):
        winutil.keep_awake(False)
        if self.vthread is not None:
            self.vthread.deleteLater()
        self.vthread = None
        self.verify_btn.setEnabled(True)
        self.check_link.setEnabled(not self.running)

    # ================================================================ close
    def closeEvent(self, e: QCloseEvent):
        if self.running:
            if not self._ask_cancel():
                e.ignore()
                return
            if self.job is not None:
                self.job.wait(15000)
        if self.vthread is not None:
            self.vthread.cancel()
            self.vthread.wait(15000)
        if self.report_dialog is not None:
            self.report_dialog.close()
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
