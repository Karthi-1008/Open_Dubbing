"""Turning video into tiny thumbnails, and finding exact picture cuts.

Matching uses the PICTURE, never the audio: the two versions are in different
languages. Each video is decoded once into 16x16 grey thumbnails, 10 per second,
taken from the centre of the frame (so TV logos, burned-in subtitles and black bars
don't matter). A 2-hour film is about 20 MB of thumbnails.
"""
from __future__ import annotations

import re
import subprocess
import threading
from typing import Callable, Optional, Tuple

import numpy as np

from .errors import MediaError
from .media import MediaInfo
from .tools import CancelToken, Tools, drain, tail

THUMB = 16
Crop = Optional[Tuple[int, int, int, int]]  # (w, h, x, y)

_BAR_LEVEL = 24      # a bar is at most this bright in every sampled frame
_BAR_WIDTH = 96      # width of the small frames used to find the bars ourselves


def _sample_gray(tools: Tools, info: MediaInfo, frac: float, token: CancelToken,
                 width: int = _BAR_WIDTH) -> Optional[np.ndarray]:
    """One frame near ``frac`` of the video, as a small grey picture."""
    if info.width <= 0 or info.height <= 0:
        return None
    h = max(2, int(round(width * info.height / info.width)) // 2 * 2)
    rc, out, _ = tools.run(tools.ffmpeg_args(
        "-ss", f"{info.duration * frac:.2f}", "-i", info.path, "-frames:v", "1",
        "-map", f"0:{info.vidx}", "-an", "-sn", "-dn",
        "-vf", f"scale={width}:{h}:flags=area,format=gray", "-f", "rawvideo", "-"), token)
    if rc != 0 or len(out) < width * h:
        return None
    return np.frombuffer(out[: width * h], np.uint8).reshape(h, width)


def _detect_bars(tools: Tools, info: MediaInfo, token: CancelToken) -> Crop:
    """Letterbox/pillarbox bars found from the picture itself (no cropdetect needed).

    Some LGPL ffmpeg builds ship without the cropdetect filter, so a few small frames are
    read and the rows and columns that stay black in all of them are trimmed.
    """
    frames = [f for f in (_sample_gray(tools, info, frac, token)
                          for frac in (0.12, 0.37, 0.62, 0.87)) if f is not None]
    if not frames:
        return None
    h, w = frames[0].shape
    bright = np.max(np.stack(frames).astype(np.int16), axis=0)
    rows = np.where(bright.max(axis=1) >= _BAR_LEVEL)[0]
    cols = np.where(bright.max(axis=0) >= _BAR_LEVEL)[0]
    if not len(rows) or not len(cols):
        return None
    sx, sy = info.width / w, info.height / h
    x0, y0 = int(round(cols[0] * sx)), int(round(rows[0] * sy))
    cw = int(round((cols[-1] + 1) * sx)) - x0
    ch = int(round((rows[-1] + 1) * sy)) - y0
    if cw * ch < 0.3 * info.width * info.height:
        return None
    if cw >= info.width * 0.98 and ch >= info.height * 0.98:
        return None
    return (cw - cw % 2, ch - ch % 2, x0, y0)


def detect_crop(tools: Tools, info: MediaInfo, token: CancelToken) -> Crop:
    """Union of ffmpeg cropdetect boxes at several points -> letterbox/pillarbox bars removed."""
    boxes = []
    for frac in (0.12, 0.27, 0.42, 0.57, 0.72, 0.87):
        ss = info.duration * frac
        rc, _, err = tools.run(tools.ffmpeg_args(
            "-ss", f"{ss:.2f}", "-i", info.path, "-t", "4", "-map", f"0:{info.vidx}", "-an", "-sn", "-dn",
            "-vf", "cropdetect=limit=24:round=2:reset=0", "-f", "null", "-", loglevel="info"),
            token, capture_stdout=False)
        m = re.findall(rb"crop=(\d+):(\d+):(\d+):(\d+)", err)
        if m:
            w, h, x, y = map(int, m[-1])
            if w > 0 and h > 0:
                boxes.append((x, y, x + w, y + h))
    if not boxes:
        return _detect_bars(tools, info, token)
    x0 = min(b[0] for b in boxes)
    y0 = min(b[1] for b in boxes)
    x1 = max(b[2] for b in boxes)
    y1 = max(b[3] for b in boxes)
    w, h = x1 - x0, y1 - y0
    if info.width <= 0 or info.height <= 0:
        return None
    if w * h < 0.3 * info.width * info.height:     # very dark film, nonsense result
        return None
    if w >= info.width * 0.98 and h >= info.height * 0.98:
        return None
    return (w - w % 2, h - h % 2, x0, y0)


class _ScanFailed(Exception):
    pass


def _scan_once(tools: Tools, info: MediaInfo, crop: Crop, fps: int, hwaccel: bool,
               token: CancelToken, on_progress: Callable[[float], None]) -> np.ndarray:
    vf = [f"fps=fps={fps}:start_time=0"]
    if crop:
        vf.append("crop=%d:%d:%d:%d" % crop)
    vf += ["crop=iw*0.7:ih*0.62:iw*0.15:ih*0.15", f"scale={THUMB}:{THUMB}:flags=area", "format=gray"]
    args = [tools.ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin"]
    if hwaccel:
        args += ["-hwaccel", "auto"]
    args += ["-i", info.path, "-map", f"0:{info.vidx}", "-an", "-sn", "-dn", "-vf", ",".join(vf)]
    args += tools.passthrough_args() + ["-f", "rawvideo", "-pix_fmt", "gray", "-"]

    token.check()
    proc = tools.popen(args, token, stdout=subprocess.PIPE)
    err: list = []
    th = threading.Thread(target=drain, args=(proc.stderr, err), daemon=True)
    th.start()
    fsz = THUMB * THUMB
    buf = bytearray()
    expected = max(1, int(info.duration * fps))
    try:
        while True:
            chunk = proc.stdout.read(fsz * 256)
            if not chunk:
                break
            buf += chunk
            on_progress(min(1.0, len(buf) / fsz / expected))
        proc.wait()
    finally:
        token.unregister(proc)
        th.join(timeout=5)
    token.check()
    n = len(buf) // fsz
    if proc.returncode != 0 or n < 10:
        raise _ScanFailed(tail(err) or f"ffmpeg exit code {proc.returncode}")
    if hwaccel and n < 0.9 * expected:
        raise _ScanFailed(f"GPU decode stopped early ({n} of ~{expected} frames)")
    return np.frombuffer(bytes(buf[: n * fsz]), np.uint8).reshape(n, fsz).copy()


def scan_thumbnails(tools: Tools, info: MediaInfo, crop: Crop, fps: int, hwaccel: bool,
                    token: CancelToken, on_progress: Callable[[float], None],
                    log: Callable[[str], None]) -> np.ndarray:
    """All thumbnails of one video as uint8 array (frames, 256). GPU first, CPU fallback."""
    last = ""
    for hw in ([True, False] if hwaccel else [False]):
        try:
            return _scan_once(tools, info, crop, fps, hw, token, on_progress)
        except _ScanFailed as e:
            last = str(e)
            if hw:
                log(f"GPU decoding of {info.path} failed, retrying on the CPU: {last[-300:]}")
                on_progress(0.0)
    raise MediaError("The video could not be decoded: " + info.path.replace("\\", "/").split("/")[-1], last)


def snap_to_cut(tools: Tools, info: MediaInfo, t: float, token: CancelToken,
                max_shift: float = 0.45) -> Tuple[float, bool]:
    """Exact time (dub timeline) of the hard picture cut nearest ``t``, or ``t`` if none."""
    t0 = max(0.0, t - 0.8)
    seek = max(0.0, t0 - info.start)
    W, H = 64, 36
    args = [tools.ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "info", "-ss", f"{seek:.3f}", "-t", "1.6",
            "-copyts", "-i", info.path, "-map", f"0:{info.vidx}", "-an", "-sn", "-dn",
            "-vf", f"scale={W}:{H}:flags=area,format=gray,showinfo"] + tools.passthrough_args() + \
        ["-f", "rawvideo", "-"]
    rc, out, err = tools.run(args, token)
    pts = [float(x) for x in re.findall(rb"pts_time:\s*(-?[\d.]+)", err)]
    n = min(len(out) // (W * H), len(pts))
    if rc != 0 or n < 4:
        return t, False
    fr = np.frombuffer(out[: n * W * H], np.uint8).reshape(n, -1).astype(np.int16)
    dif = np.abs(np.diff(fr, axis=0)).mean(1)
    times = np.array(pts[1:n])
    near = np.abs(times - t) <= max_shift
    if not near.any():
        return t, False
    i = int(np.argmax(np.where(near, dif, -1)))
    med = float(np.median(dif))
    if dif[i] >= 8 and dif[i] >= 3 * max(med, 1.0):
        return float(times[i]), True
    return t, False
