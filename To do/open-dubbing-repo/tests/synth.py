"""Synthetic thumbnail streams for fast, ffmpeg-free alignment tests."""
from typing import List, Optional, Tuple

import numpy as np

F = 10          # thumbnails per second, as in the app
DIM = 256       # 16 x 16 grey


def film(seconds: float, seed: int = 1) -> np.ndarray:
    """Smoothly changing, never repeating 'footage' with a hard scene cut every few seconds."""
    rng = np.random.default_rng(seed)
    n = int(seconds * F)
    out = np.empty((n, DIM), np.float32)
    i = 0
    while i < n:
        shot = int(rng.integers(25, 80))                    # 2.5 - 8 s shots
        a, b = rng.uniform(0, 255, (2, DIM)).astype(np.float32)
        a = _blur(a)
        b = _blur(b)
        k = np.linspace(0, 1, shot, dtype=np.float32)[:, None]
        seg = a * (1 - k) + b * k
        m = min(shot, n - i)
        out[i:i + m] = seg[:m]
        i += m
    out += rng.normal(0, 2.0, out.shape).astype(np.float32)
    return np.clip(out, 0, 255).astype(np.uint8)


def _blur(v: np.ndarray) -> np.ndarray:
    img = v.reshape(16, 16)
    for _ in range(2):
        img = (img + np.roll(img, 1, 0) + np.roll(img, -1, 0) + np.roll(img, 1, 1) + np.roll(img, -1, 1)) / 5
    img = (img - img.min()) / max(1e-6, np.ptp(img)) * 230 + 10
    return img.reshape(-1).astype(np.float32)


def dub_from(orig: np.ndarray, keep: List[Tuple[float, float]], ratio: float = 1.0,
             intro: float = 0.0, seed: int = 99) -> Tuple[np.ndarray, List[Tuple[float, float, float]]]:
    """Cut ``keep`` ranges (original seconds) out of ``orig`` and play them ``ratio`` times faster.
    Returns the dub thumbnails and the truth as (dub_start, dub_end, offset) per kept range,
    with original_time = ratio * dub_time + offset."""
    parts, truth = [], []
    t = 0.0
    if intro > 0:
        parts.append(film(intro, seed))
        t = len(parts[0]) / F
    for o0, o1 in keep:
        n = int(round((o1 - o0) / ratio * F))
        idx = np.clip(np.rint((o0 + ratio * np.arange(n) / F) * F).astype(np.int64), 0, len(orig) - 1)
        parts.append(orig[idx])
        truth.append((t, t + n / F, o0 - ratio * t))
        t += n / F
    return np.concatenate(parts), truth


def offset_at(al, dub_time: float) -> Optional[float]:
    for p in al.pieces:
        if p.dub_start <= dub_time < p.dub_end:
            return p.offset
    return None
