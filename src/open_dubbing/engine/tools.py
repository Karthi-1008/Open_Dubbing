"""Finding and running ffmpeg / ffprobe, with cancellation support.

Lookup order for the binaries:
  1. the folder in the ``OPEN_DUBBING_FFMPEG_DIR`` environment variable
  2. the copy bundled inside the packaged app (PyInstaller ``ffmpeg`` folder)
  3. ``vendor/ffmpeg`` in a source checkout (filled by ``scripts/get_ffmpeg.ps1``)
  4. ``ffmpeg`` / ``ffprobe`` on PATH
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from typing import Iterable, List, Optional, Sequence

from .errors import Cancelled, ToolsMissing

# Never flash a console window when the GUI (a windowed exe) starts ffmpeg.
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0


def _kill(proc: subprocess.Popen) -> None:
    try:
        if proc.poll() is None:
            proc.kill()
    except OSError:
        pass


class CancelToken:
    """Thread-safe cancel flag that also kills the ffmpeg processes registered with it.

    Child tokens are cancelled together with their parent, and can also be cancelled
    on their own (used to stop a parallel sibling when one task fails).
    """

    def __init__(self, parent: Optional["CancelToken"] = None):
        self._event = threading.Event()
        self._lock = threading.Lock()
        self._procs: set = set()
        self._children: List["CancelToken"] = []
        self._parent = parent
        if parent is not None:
            parent._add_child(self)

    def _add_child(self, child: "CancelToken") -> None:
        with self._lock:
            self._children.append(child)
        if self.cancelled:
            child.cancel()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set() or (self._parent is not None and self._parent.cancelled)

    def cancel(self) -> None:
        self._event.set()
        with self._lock:
            procs = list(self._procs)
            children = list(self._children)
        for p in procs:
            _kill(p)
        for c in children:
            c.cancel()

    def check(self) -> None:
        if self.cancelled:
            raise Cancelled()

    def register(self, proc: subprocess.Popen) -> None:
        with self._lock:
            self._procs.add(proc)
        if self.cancelled:
            _kill(proc)

    def unregister(self, proc: subprocess.Popen) -> None:
        with self._lock:
            self._procs.discard(proc)


def _candidate_dirs() -> Iterable[Path]:
    env = os.environ.get("OPEN_DUBBING_FFMPEG_DIR")
    if env:
        yield Path(env)
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        yield Path(meipass) / "ffmpeg"
    if getattr(sys, "frozen", False):
        yield Path(sys.executable).resolve().parent / "ffmpeg"
    for up in list(Path(__file__).resolve().parents)[:5]:
        yield up / "vendor" / "ffmpeg"


class Tools:
    """Paths to ffmpeg/ffprobe plus small helpers to run them."""

    def __init__(self, ffmpeg: str, ffprobe: str):
        self.ffmpeg = ffmpeg
        self.ffprobe = ffprobe
        self._passthrough: Optional[List[str]] = None

    @classmethod
    def discover(cls) -> "Tools":
        ext = ".exe" if os.name == "nt" else ""
        for d in _candidate_dirs():
            f, p = d / f"ffmpeg{ext}", d / f"ffprobe{ext}"
            if f.is_file() and p.is_file():
                return cls(str(f), str(p))
        f, p = shutil.which("ffmpeg"), shutil.which("ffprobe")
        if f and p:
            return cls(f, p)
        raise ToolsMissing(
            "ffmpeg was not found.",
            "Open Dubbing needs ffmpeg.exe and ffprobe.exe. The packaged app includes them; when running "
            "from source, run scripts/get_ffmpeg.ps1 or put ffmpeg on PATH, or set OPEN_DUBBING_FFMPEG_DIR.")

    # ----------------------------------------------------------------- processes
    def popen(self, args: Sequence[str], token: Optional[CancelToken], *, stdin=subprocess.DEVNULL,
              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) -> subprocess.Popen:
        proc = subprocess.Popen(list(args), stdin=stdin, stdout=stdout, stderr=stderr,
                                creationflags=NO_WINDOW)
        if token is not None:
            token.register(proc)
        return proc

    def run(self, args: Sequence[str], token: Optional[CancelToken], *, capture_stdout: bool = True):
        """Run to completion. Returns (returncode, stdout bytes, stderr bytes)."""
        if token is not None:
            token.check()
        proc = self.popen(args, token, stdout=subprocess.PIPE if capture_stdout else subprocess.DEVNULL)
        try:
            out, err = proc.communicate()
        finally:
            if token is not None:
                token.unregister(proc)
        if token is not None:
            token.check()
        return proc.returncode, out or b"", err or b""

    # ------------------------------------------------------------------- helpers
    def ffmpeg_args(self, *args: str, loglevel: str = "error", stdin: bool = False) -> List[str]:
        base = [self.ffmpeg, "-hide_banner", "-loglevel", loglevel]
        if not stdin:
            base.append("-nostdin")
        return base + list(args)

    def passthrough_args(self) -> List[str]:
        """``-fps_mode passthrough`` on ffmpeg >= 5.1, ``-vsync passthrough`` before that."""
        if self._passthrough is None:
            rc, _, _ = self.run(self.ffmpeg_args("-f", "lavfi", "-i", "nullsrc=d=0.1",
                                                 "-fps_mode", "passthrough", "-f", "null", "-"), None)
            self._passthrough = ["-fps_mode", "passthrough"] if rc == 0 else ["-vsync", "passthrough"]
        return self._passthrough

    def version(self) -> str:
        rc, out, _ = self.run([self.ffmpeg, "-hide_banner", "-version"], None)
        first = out.decode("utf-8", "replace").splitlines()[:1]
        return first[0] if rc == 0 and first else "unknown"


def drain(pipe, sink: list) -> None:
    """Read a pipe to the end into ``sink`` (used on a thread for stderr)."""
    try:
        for chunk in iter(lambda: pipe.read(65536), b""):
            sink.append(chunk)
    except (OSError, ValueError):
        pass


def tail(chunks: list, limit: int = 3000) -> str:
    return b"".join(chunks).decode("utf-8", "replace")[-limit:]


def cancelled_or(token: Optional[CancelToken]) -> None:
    if token is not None and token.cancelled:
        raise Cancelled()
