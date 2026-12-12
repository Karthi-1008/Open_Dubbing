"""Synthetic test films with known edits, plus an end-to-end self-test.

Used by the test-suite and by ``OpenDubbing.exe --self-test`` (run in CI on the built exe,
so the packaged ffmpeg, numpy and engine are all exercised together).

Only ffmpeg's built-in generators and encoders are used (mpeg4, flac, aac), so this
works with the LGPL ffmpeg build that ships inside the app.
"""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
from dataclasses import dataclass
from typing import List, Optional, Tuple

import numpy as np

from .engine.tools import NO_WINDOW, Tools

RATE = "24000/1001"
SIZE = "320x180"
PAL = 25 / (24000 / 1001)
_SOURCES = [   # content that keeps changing over time, like real footage (no repeating patterns)
    "mandelbrot=s={S}:r={R}:start_x={x}:start_y={y}:start_scale=3:end_scale=0.01:end_pts=600",
    "life=s=40x24:r=12:mold=10:ratio=0.3:seed={seed}:death_color=#C83232:life_color=#00ff00,"
    "scale={S}:flags=neighbor,fps={R}",
]
_MANDEL_POINTS = [(-0.743643887037158, 0.131825904205311), (-0.7453, 0.1127), (-1.25066, 0.02012),
                  (-0.235125, 0.827215), (0.3015, -0.0200), (-1.768778833, -0.001738996)]


@dataclass
class TestMedia:
    original: str
    dub: str
    truth_audio: str                     # dub-language audio laid on the ORIGINAL timeline
    keep: List[Tuple[float, float]]      # original-time ranges present in the dub
    intro: float                         # seconds of dub-only title card at the start
    duration: float
    speed: float


def _run(args: List[str]) -> None:
    r = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                       creationflags=NO_WINDOW)
    if r.returncode != 0:
        raise RuntimeError("ffmpeg failed while making test media:\n" + r.stderr.decode("utf-8", "replace")[-2000:])


def make_media(tools: Tools, folder: str, duration: float = 180.0, section: float = 20.0,
               keep: Optional[List[Tuple[float, float]]] = None, speed: float = 1.0,
               letterbox: bool = False, intro: float = 3.0) -> TestMedia:
    """Original film (varied generated pictures, pink noise audio) and a dub made from it by
    cutting, re-scaling, adding a logo and a dub-only title card, optionally sped up."""
    os.makedirs(folder, exist_ok=True)
    n = int(round(duration / section))
    duration = n * section
    if keep is None:
        d = duration
        keep = [(0.08 * d, 0.40 * d), (0.40 * d + 6, 0.55 * d), (0.55 * d + 2, 0.55 * d + 7),
                (0.55 * d + 12, 0.95 * d)]
    fc, parts = [], []
    for i in range(n):
        x, y = _MANDEL_POINTS[(i // len(_SOURCES)) % len(_MANDEL_POINTS)]
        src = _SOURCES[i % len(_SOURCES)].format(S=SIZE, R=RATE, seed=i + 1, x=x, y=y)
        fc.append(f"{src},trim=duration={section},setpts=PTS-STARTPTS,hue=h={i * 37},setsar=1,format=yuv420p[s{i}]")
        parts.append(f"[s{i}]")
    fc.append(f"{''.join(parts)}concat=n={n}:v=1:a=0[v]")
    fc.append(f"anoisesrc=d={duration}:c=pink:r=48000:a=0.3:seed=1,aformat=channel_layouts=stereo[a]")
    original = os.path.join(folder, "original.mkv")
    _run([tools.ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-filter_complex", ";".join(fc),
          "-map", "[v]", "-map", "[a]", "-c:v", "mpeg4", "-q:v", "4", "-c:a", "flac", original])
    truth = os.path.join(folder, "dub_truth.flac")
    _run([tools.ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
          f"anoisesrc=d={duration}:c=white:r=48000:a=0.25:seed=2,lowpass=f=9000,aformat=channel_layouts=stereo",
          "-c:a", "flac", truth])

    fc, vs, as_ = [], [], []
    if intro > 0:
        fc.append(f"testsrc=s={SIZE}:r={RATE}:d={intro},format=yuv420p[tv]")
        fc.append(f"anoisesrc=d={intro}:c=brown:r=48000:a=0.3:seed=3,aformat=channel_layouts=stereo[ta]")
        vs.append("[tv]")
        as_.append("[ta]")
    fc.append(f"[0:v]split={len(keep)}" + "".join(f"[v{i}]" for i in range(len(keep))))
    fc.append(f"[1:a]asplit={len(keep)}" + "".join(f"[a{i}]" for i in range(len(keep))))
    for i, (a, b) in enumerate(keep):
        fc.append(f"[v{i}]trim={a}:{b},setpts=PTS-STARTPTS[kv{i}]")
        fc.append(f"[a{i}]atrim={a}:{b},asetpts=PTS-STARTPTS[ka{i}]")
        vs.append(f"[kv{i}]")
        as_.append(f"[ka{i}]")
    fc.append("".join(v + a for v, a in zip(vs, as_)) + f"concat=n={len(vs)}:v=1:a=1[cv][ca]")
    # The LGPL build that ships with the app has no "eq" filter, so brightness/contrast are changed
    # with "curves" (a lookup table) and the saturation with "hue".
    post = ("scale=240:136,curves=all='0/0.05 1/0.95',hue=s=0.8,"
            "drawbox=x=4:y=4:w=36:h=16:color=yellow@0.9:t=fill")
    if letterbox:
        post += ",pad=240:180:0:22:black"
    apost = "anull"
    if speed != 1.0:
        post = f"setpts=PTS/{speed},fps=25," + post
        apost = f"asetrate={round(48000 * speed)},aresample=48000"
    fc.append(f"[cv]{post}[ov]")
    fc.append(f"[ca]{apost}[oa]")
    dub = os.path.join(folder, "dub.mp4")
    _run([tools.ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", original, "-i", truth,
          "-filter_complex", ";".join(fc), "-map", "[ov]", "-map", "[oa]", "-c:v", "mpeg4", "-q:v", "6",
          "-c:a", "aac", "-b:a", "160k", "-metadata:s:a:0", "language=tam", dub])
    with open(os.path.join(folder, "keep.json"), "w", encoding="utf-8") as f:
        json.dump(keep, f)
    return TestMedia(original, dub, truth, list(keep), intro, duration, speed)


def decode_mono(tools: Tools, path: str, sr: int = 8000, stream: str = "0:a:0") -> np.ndarray:
    r = subprocess.run([tools.ffmpeg, "-v", "error", "-nostdin", "-i", path, "-map", stream, "-ac", "1",
                        "-ar", str(sr), "-f", "f32le", "-"], stdin=subprocess.DEVNULL, capture_output=True,
                       creationflags=NO_WINDOW)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode("utf-8", "replace")[-1000:])
    return np.frombuffer(r.stdout, np.float32)


def check_output(tools: Tools, media: TestMedia, output: str, sr: int = 8000):
    """Compare the output's audio with the ground truth in 0.5 s windows.
    Returns (windows checked, windows with the wrong source, list of sync errors in ms)."""
    out = decode_mono(tools, output, sr)
    tam = decode_mono(tools, media.truth_audio, sr)
    org = decode_mono(tools, media.original, sr)
    n = min(len(out), len(tam), len(org))
    W, HOP, LAG = int(0.5 * sr), int(0.25 * sr), int(0.25 * sr)

    def best(x, ref, i):
        lo, hi = max(0, i - LAG), min(len(ref), i + W + LAG)
        r = ref[lo:hi]
        c = np.correlate(r, x, "valid")
        e = np.sqrt(np.convolve(r * r, np.ones(len(x)), "valid") * float((x * x).sum())) + 1e-9
        c = c / e
        k = int(np.argmax(c))
        return float(c[k]), (lo + k - i) / sr

    def expected(t):
        if any(a + 0.06 <= t and t + 0.5 <= b - 0.06 for a, b in media.keep):
            return "T"
        if all(t + 0.5 <= a - 0.06 or t >= b + 0.06 for a, b in media.keep):
            return "O"
        return "edge"

    total, wrong, lags = 0, 0, []
    for i in range(0, n - W - LAG, HOP):
        exp = expected(i / sr)
        if exp == "edge":
            continue
        x = out[i:i + W]
        ct, lt = best(x, tam, i)
        co, _ = best(x, org, i)
        got = "T" if ct > co else "O"
        total += 1
        if got != exp:
            wrong += 1
        elif got == "T":
            lags.append(lt * 1000)
    return total, wrong, lags


def run_self_test(full: bool = True, log=print) -> bool:
    """Check ffmpeg, then (full) make a small test film, process it and verify the result."""
    from .engine import JobOptions, run_job

    tools = Tools.discover()
    log(f"ffmpeg : {tools.ffmpeg}")
    log(f"ffprobe: {tools.ffprobe}")
    log(f"version: {tools.version()}")
    if not full:
        return True
    with tempfile.TemporaryDirectory(prefix="open-dubbing-selftest-") as tmp:
        media = make_media(tools, os.path.join(tmp, "media"), duration=180, section=20, speed=PAL)
        out_dir = os.path.join(tmp, "out")
        os.makedirs(out_dir)
        res = run_job(JobOptions(media.original, media.dub, out_dir, hwaccel=False), tools=tools, log=log)
        total, wrong, lags = check_output(tools, media, res.output_path)
        p95 = float(np.percentile(np.abs(lags), 95)) if lags else 999.0
        log(f"result : ratio {res.ratio:.5f}, coverage {res.dub_coverage:.1%}, gaps {res.gaps}, "
            f"windows {total}, wrong {wrong}, sync p95 {p95:.0f} ms")
        ok = abs(res.ratio - PAL) < 1e-3 and total > 50 and wrong <= 2 and p95 < 90
        log("SELF-TEST " + ("PASSED" if ok else "FAILED"))
        return ok
