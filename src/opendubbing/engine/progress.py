"""Overall progress across the job's stages, with a time-left estimate."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

# (key, label shown to the user, relative weight ~ share of the total time on a typical PC)
STAGES: List[Tuple[str, str, float]] = [
    ("check", "Checking the videos", 0.03),
    ("scan", "Scanning both videos", 0.68),
    ("match", "Matching the scenes", 0.04),
    ("cuts", "Finding the exact cut points", 0.02),
    ("audio", "Preparing the audio", 0.09),
    ("write", "Writing the final video", 0.14),
]


@dataclass
class ProgressUpdate:
    fraction: float               # 0..1 for the whole job
    stage: str                    # user-facing stage label
    step: int                     # 1-based stage number
    steps: int
    eta_seconds: Optional[float]  # None until there is enough data


class Progress:
    def __init__(self, callback: Optional[Callable[[ProgressUpdate], None]] = None,
                 min_interval: float = 0.05):
        self._cb = callback
        self._lock = threading.Lock()
        total = sum(w for _, _, w in STAGES)
        self._weights: Dict[str, float] = {k: w / total for k, _, w in STAGES}
        self._labels = {k: label for k, label, _ in STAGES}
        self._order = [k for k, _, _ in STAGES]
        self._base = 0.0
        self._key = self._order[0]
        self._value = 0.0
        self._t0 = time.monotonic()
        self._last_emit = 0.0
        self._eta: Optional[float] = None
        self._min_interval = min_interval

    def begin(self, key: str) -> None:
        with self._lock:
            i = self._order.index(key)
            self._base = sum(self._weights[k] for k in self._order[:i])
            self._key = key
            self._value = max(self._value, self._base)
        self._emit(force=True)

    def update(self, frac: float) -> None:
        frac = min(1.0, max(0.0, frac))
        with self._lock:
            self._value = max(self._value, self._base + self._weights[self._key] * frac)
        self._emit()

    def finish(self) -> None:
        with self._lock:
            self._value = 1.0
            self._eta = 0.0
        self._emit(force=True)

    @property
    def value(self) -> float:
        return self._value

    def _emit(self, force: bool = False) -> None:
        if self._cb is None:
            return
        now = time.monotonic()
        with self._lock:
            if not force and now - self._last_emit < self._min_interval:
                return
            self._last_emit = now
            f = self._value
            elapsed = now - self._t0
            if f >= 1.0:
                self._eta = 0.0
            elif f > 0.03 and elapsed > 6:
                raw = elapsed * (1 - f) / f
                self._eta = raw if self._eta is None else 0.85 * self._eta + 0.15 * raw
            upd = ProgressUpdate(f, self._labels[self._key], self._order.index(self._key) + 1,
                                 len(self._order), self._eta)
        self._cb(upd)
