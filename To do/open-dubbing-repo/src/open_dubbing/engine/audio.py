"""Decoding the two audio tracks and mixing the final one.

Both tracks are decoded to raw 16-bit PCM files on disk and read through numpy
memory maps, then mixed in 20-second blocks straight into ffmpeg's stdin. RAM use
stays small even for a 3-hour film with 5.1 sound.
"""
from __future__ import annotations

import math
import os
import re
import subprocess
import threading
from typing import Callable, List, Optional

import numpy as np

from .align import SR, Alignment
from .errors import MediaError
from .media import MediaInfo
from .tools import CancelToken, Tools, drain, tail


def extract_audio(tools: Tools, info: MediaInfo, out_path: str, channels: int, token: CancelToken,
                  on_progress: Callable[[float], None], ratio: float = 1.0) -> None:
    """Decode the first audio track to raw s16le at 48 kHz. ``ratio`` != 1 undoes a speed-up
    (pitch included) by playing the samples at SR / ratio, exactly as PAL speed-up was made."""
    af = [f"aresample={SR}:async=1:first_pts=0"]
    if abs(ratio - 1) > 1e-9:
        af += [f"asetrate={round(SR / ratio)}", f"aresample={SR}"]
    args = tools.ffmpeg_args("-y", "-i", info.path, "-map", f"0:{info.aidx}", "-vn", "-sn", "-dn",
                             "-af", ",".join(af), "-ac", str(channels), "-ar", str(SR),
                             "-f", "s16le", "-acodec", "pcm_s16le", "-progress", "pipe:1", "-nostats",
                             out_path)
    token.check()
    proc = tools.popen(args, token, stdout=subprocess.PIPE)
    err: list = []
    th = threading.Thread(target=drain, args=(proc.stderr, err), daemon=True)
    th.start()
    total = max(1e-3, info.duration * ratio)
    try:
        for line in iter(proc.stdout.readline, b""):
            m = re.match(rb"out_time_(?:us|ms)=(\d+)", line)
            if m:
                on_progress(min(1.0, int(m.group(1)) / 1e6 / total))
        proc.wait()
    finally:
        token.unregister(proc)
        th.join(timeout=5)
    token.check()
    if proc.returncode != 0:
        raise MediaError("The audio could not be decoded: " + os.path.basename(info.path), tail(err))
    on_progress(1.0)


def open_raw(path: str, channels: int) -> np.ndarray:
    n = os.path.getsize(path) // (2 * channels)
    if n == 0:
        return np.zeros((0, channels), np.int16)
    return np.memmap(path, dtype="<i2", mode="r", shape=(n, channels))


def plan_output(al: Alignment, n_orig: int, n_dub: int) -> List[List[int]]:
    """Dub pieces -> [A, B, S]: output samples [A, B) come from (stretched) dub sample S."""
    r = al.ratio
    segs = []
    for p in al.segments:
        A = int(round((r * p.dub_start + p.offset) * SR))
        B = int(round((r * p.dub_end + p.offset) * SR))
        S = int(round(r * p.dub_start * SR))
        if A < 0:
            S -= A
            A = 0
        if S < 0:
            A -= S
            S = 0
        B = min(B, n_orig, A + (n_dub - S))
        if B - A >= int(0.05 * SR):
            segs.append([A, B, S])
    segs.sort()
    out: List[List[int]] = []
    for A, B, S in segs:                      # overlaps: the earlier piece wins
        if out and A < out[-1][1]:
            cut = out[-1][1] - A
            A += cut
            S += cut
            if B - A < int(0.05 * SR):
                continue
        out.append([A, B, S])
    return out


def level_gain(O: np.ndarray, T: np.ndarray, segs) -> float:
    """Gain for the original audio so the filled gaps are as loud as the dub."""
    tot = sum(B - A for A, B, _ in segs)
    if tot < SR * 5:
        return 1.0
    eo = et = 0.0
    picks = np.linspace(0, tot - SR, num=min(300, int(tot // SR)), dtype=np.int64)
    starts = np.cumsum([0] + [B - A for A, B, _ in segs])
    for p in picks:
        k = int(np.searchsorted(starts, p, side="right") - 1)
        A, B, S = segs[k]
        off = int(p - starts[k])
        n = min(SR, B - A - off, len(T) - S - off)
        if n <= 0:
            continue
        o = O[A + off: A + off + n].astype(np.float64)
        t = T[S + off: S + off + n].astype(np.float64)
        eo += float((o * o).sum())
        et += float((t * t).sum())
    if eo <= 0 or et <= 0:
        return 1.0
    return float(min(4.0, max(0.25, math.sqrt(et / eo))))


def render(O: np.ndarray, T: np.ndarray, segs, write: Callable[[bytes], None], gain: float,
           fade_ms: float, token: CancelToken, on_progress: Callable[[float], None]) -> None:
    """Mix: original audio (times ``gain``) everywhere, dub audio over each segment, short
    linear crossfades where a segment meets original audio. Written in 20 s blocks."""
    nO = len(O)
    Fd = max(1, int(fade_ms * SR / 1000))
    info = []
    for k, (A, B, S) in enumerate(segs):
        fi = A > 0 and not (k > 0 and segs[k - 1][1] == A)
        fo = B < nO and not (k + 1 < len(segs) and segs[k + 1][0] == B)
        info.append((A, B, S, fi, fo))
    BS = SR * 20
    j0 = 0
    for b0 in range(0, nO, BS):
        token.check()
        b1 = min(nO, b0 + BS)
        o = O[b0:b1].astype(np.float32) * gain
        while j0 < len(info) and info[j0][1] <= b0:
            j0 += 1
        for A, B, S, fi, fo in info[j0:]:
            if A >= b1:
                break
            lo, hi = max(A, b0), min(B, b1)
            if hi <= lo:
                continue
            n = np.arange(lo, hi)
            m = np.ones(hi - lo, np.float32)
            if fi:
                m = np.minimum(m, (n - A + 1) / Fd)
            if fo:
                m = np.minimum(m, (B - n) / Fd)
            t = T[S + lo - A: S + hi - A].astype(np.float32)
            sl = slice(lo - b0, hi - b0)
            o[sl] = o[sl] * (1 - m)[:, None] + t * m[:, None]
        np.clip(o, -32768, 32767, out=o)
        write(o.astype("<i2").tobytes())
        on_progress(b1 / max(1, nO))


def mux(tools: Tools, orig: MediaInfo, raw_channels: int, out_path: str, produce: Callable[[Callable], None],
        token: CancelToken, *, keep_original_audio: bool, language: str, title: str,
        codec: str = "aac", bitrate: Optional[str] = None) -> None:
    """Copy the original video (no re-encode) + new audio fed through stdin into ``out_path`` (MKV)."""
    C = raw_channels
    br = bitrate or ("192k" if C <= 2 else "384k" if C <= 6 else "512k")
    args = tools.ffmpeg_args("-y", "-i", orig.path, "-f", "s16le", "-ar", str(SR), "-ac", str(C),
                             "-i", "pipe:0", "-map", f"0:{orig.vidx}", "-map", "1:a", stdin=True)
    if keep_original_audio and orig.has_audio:
        args += ["-map", f"0:{orig.aidx}"]
    args += ["-map", "0:s?", "-map", "0:t?", "-c:s", "copy", "-c:t", "copy",
             "-map_metadata", "0", "-map_chapters", "0", "-c:v", "copy"]
    args += {"aac": ["-c:a:0", "aac", "-b:a:0", br], "ac3": ["-c:a:0", "ac3", "-b:a:0", br],
             "flac": ["-c:a:0", "flac"]}[codec]
    args += ["-metadata:s:a:0", f"language={language or 'und'}", "-metadata:s:a:0", f"title={title}",
             "-disposition:a:0", "default"]
    if keep_original_audio and orig.has_audio:
        args += ["-c:a:1", "copy", "-disposition:a:1", "0"]
    args += ["-f", "matroska", out_path]

    token.check()
    proc = tools.popen(args, token, stdin=subprocess.PIPE)
    err: list = []
    th = threading.Thread(target=drain, args=(proc.stderr, err), daemon=True)
    th.start()
    broken = False
    try:
        def write(data: bytes) -> None:
            proc.stdin.write(data)
        try:
            produce(write)
            proc.stdin.close()
        except (BrokenPipeError, OSError):
            broken = True
        except BaseException:
            proc.kill()          # cancelled or failed while mixing: don't leave ffmpeg waiting
            proc.wait()
            raise
        proc.wait()
    finally:
        token.unregister(proc)
        th.join(timeout=5)
        try:
            proc.stdin.close()
        except OSError:
            pass
    token.check()
    if proc.returncode != 0 or broken:
        raise MediaError("The final video could not be written.", tail(err))
