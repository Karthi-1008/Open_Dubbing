"""Background threads: probing a dropped file, and running the whole job."""
from __future__ import annotations

import collections
import traceback

from PySide6.QtCore import QObject, QRunnable, QThread, Signal

from ..engine import (Cancelled, CancelToken, OpenDubbingError, JobOptions, JobResult, MediaInfo, ProgressUpdate,
                      Tools, probe, run_job)


class ProbeHub(QObject):
    """Lives on the UI thread for the whole session; probe tasks report through it.
    (A per-task QObject could be deleted with its task before the queued signal arrives.)"""

    done = Signal(str, int, object)        # which, ticket, MediaInfo
    failed = Signal(str, int, str)         # which, ticket, message


class ProbeTask(QRunnable):
    """Reads a video's details with ffprobe off the UI thread. `ticket` lets the window ignore
    answers for a file the user has already replaced."""

    def __init__(self, tools: Tools, path: str, which: str, ticket: int, hub: ProbeHub):
        super().__init__()
        self.tools, self.path, self.which, self.ticket, self.hub = tools, path, which, ticket, hub
        self.setAutoDelete(True)

    def run(self):
        try:
            info: MediaInfo = probe(self.tools, self.path)
            self.hub.done.emit(self.which, self.ticket, info)
        except OpenDubbingError as e:
            self.hub.failed.emit(self.which, self.ticket, e.message)
        except Exception as e:  # pragma: no cover - defensive
            self.hub.failed.emit(self.which, self.ticket, f"Couldn't read this file ({type(e).__name__}).")


class JobThread(QThread):
    """Runs the engine. Keeps a short log tail in memory only (shown if something goes wrong)."""

    progressed = Signal(object)            # ProgressUpdate
    succeeded = Signal(object)             # JobResult
    failed = Signal(str, str)              # message, details
    cancelled = Signal()

    def __init__(self, opts: JobOptions, tools: Tools, parent=None):
        super().__init__(parent)
        self.opts = opts
        self.tools = tools
        self.token = CancelToken()
        self._log = collections.deque(maxlen=200)

    def cancel(self):
        self.token.cancel()

    def _on_progress(self, u: ProgressUpdate):
        self.progressed.emit(u)

    def log_text(self) -> str:
        return "\n".join(self._log)

    def run(self):
        try:
            result: JobResult = run_job(self.opts, on_progress=self._on_progress, token=self.token,
                                        log=self._log.append, tools=self.tools)
        except Cancelled:
            self.cancelled.emit()
        except OpenDubbingError as e:
            if self.token.cancelled:
                self.cancelled.emit()
                return
            details = "\n\n".join(x for x in (e.details, self.log_text()) if x)
            self.failed.emit(e.message, details)
        except MemoryError:
            self.failed.emit("Your PC ran out of memory. Close other programs and try again.",
                             self.log_text())
        except Exception as e:
            if self.token.cancelled:
                self.cancelled.emit()
                return
            details = traceback.format_exc() + "\n" + self.log_text()
            self.failed.emit(f"Something unexpected went wrong ({type(e).__name__}: {e}).", details)
        else:
            self.succeeded.emit(result)

