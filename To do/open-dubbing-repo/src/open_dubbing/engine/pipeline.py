"""The whole job: two videos in, one finished video out."""
from __future__ import annotations

import os
import shutil
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, List, Optional

from . import audio as A
from .align import SR, Alignment, align
from .errors import Cancelled, DiskSpaceError, OpenDubbingError, MediaError
from .features import detect_crop, scan_thumbnails, snap_to_cut
from .media import MediaInfo, human_size, probe
from .progress import Progress, ProgressUpdate
from .tools import CancelToken, Tools

FEATURE_FPS = 10
VIDEO_EXTENSIONS = (".mkv", ".mp4", ".m4v", ".avi", ".mov", ".ts", ".m2ts", ".mts", ".webm", ".wmv",
                    ".flv", ".mpg", ".mpeg", ".vob", ".3gp", ".ogv", ".divx", ".rm", ".rmvb", ".asf")


@dataclass
class JobOptions:
    original: str                    # full uncut video with its original audio
    dub: str                         # the dubbed video (may be cut / censored / trimmed)
    output_dir: str                  # folder for the finished video
    output_name: Optional[str] = None  # file name; default "<original name> - <Language>.mkv"
    keep_original_audio: bool = False  # also keep the original language as a second track
    level_match: bool = True         # match the loudness of the filled gaps to the dub
    hwaccel: bool = True             # GPU video decoding when available (automatic CPU fallback)
    codec: str = "aac"               # aac | ac3 | flac
    fade_ms: float = 40.0
    ratio: Optional[float] = None    # force a speed ratio (None = detect)


@dataclass
class JobResult:
    output_path: str
    duration: float                  # seconds of the finished video
    dub_coverage: float              # share of the film that now has dub audio (0..1)
    gaps: int                        # number of stretches filled with original audio
    ratio: float
    elapsed: float
    alignment: Alignment = field(repr=False, default=None)


def default_output_name(orig: MediaInfo, dub: MediaInfo) -> str:
    lang = dub.language_name or "Dubbed"
    return f"{Path(orig.path).stem} - {lang}.mkv"


def unique_path(folder: str, name: str) -> str:
    p = Path(folder) / name
    if not p.exists():
        return str(p)
    for i in range(2, 1000):
        q = p.with_name(f"{p.stem} {i}{p.suffix}")
        if not q.exists():
            return str(q)
    raise OpenDubbingError("Could not find a free output file name in " + folder)


def _parallel(token: CancelToken, fns: List[Callable[[CancelToken], object]]) -> list:
    """Run fns concurrently; if one fails, stop the others and re-raise the real error."""
    children = [CancelToken(parent=token) for _ in fns]
    results: list = [None] * len(fns)
    errors: list = [None] * len(fns)

    def run(i: int) -> None:
        try:
            results[i] = fns[i](children[i])
        except BaseException as e:  # noqa: BLE001 - re-raised below
            errors[i] = e
            for j, c in enumerate(children):
                if j != i:
                    c.cancel()

    threads = [threading.Thread(target=run, args=(i,), daemon=True) for i in range(len(fns))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    token.check()
    real = [e for e in errors if e is not None and not isinstance(e, Cancelled)]
    if real:
        raise real[0]
    if any(e is not None for e in errors):
        raise Cancelled()
    return results


def _coverage(al: Alignment, total: float):
    cov = sorted((max(0.0, a), min(total, b)) for a, b in (al.orig_range(p) for p in al.segments))
    covered, gaps, pos = 0.0, 0, 0.0
    for a, b in cov:
        if b - a <= 0.05:
            continue
        if a > pos + 0.04:
            gaps += 1
        a = max(a, pos)
        if b > a:
            covered += b - a
            pos = b
    if total > pos + 0.04:
        gaps += 1
    return covered / max(total, 1e-6), gaps


def run_job(opts: JobOptions, on_progress: Optional[Callable[[ProgressUpdate], None]] = None,
            token: Optional[CancelToken] = None, log: Optional[Callable[[str], None]] = None,
            tools: Optional[Tools] = None) -> JobResult:
    token = token or CancelToken()
    log = log or (lambda s: None)
    prog = Progress(on_progress)
    t_start = time.monotonic()

    # ---------------------------------------------------------------- 1. check
    prog.begin("check")
    tools = tools or Tools.discover()
    log(f"ffmpeg: {tools.ffmpeg}")
    if os.path.abspath(opts.original) == os.path.abspath(opts.dub):
        raise OpenDubbingError("Please choose two different videos: the original and the dubbed one.")
    orig, dub = _parallel(token, [lambda t: probe(tools, opts.original, t),
                                  lambda t: probe(tools, opts.dub, t)])
    if not orig.has_audio:
        raise MediaError("The original video has no audio track, so the gaps can't be filled.")
    if not dub.has_audio:
        raise MediaError("The dubbed video has no audio track.")
    out_dir = opts.output_dir
    if not os.path.isdir(out_dir):
        raise OpenDubbingError(f"The export folder doesn't exist: {out_dir}")
    if not os.access(out_dir, os.W_OK):
        raise OpenDubbingError(f"Open Dubbing can't write to the export folder: {out_dir}")
    channels = min(max(dub.channels, 1), 8)
    need = (orig.duration + dub.duration * 1.05) * SR * channels * 2 + orig.size * 1.02 + 200e6
    free = shutil.disk_usage(out_dir).free
    if free < need:
        raise DiskSpaceError(f"Not enough free space in the export folder. About {human_size(need)} is "
                             f"needed, {human_size(free)} is free.")
    out_path = unique_path(out_dir, opts.output_name or default_output_name(orig, dub))
    log(f"original: {orig}")
    log(f"dub: {dub}")
    log(f"output: {out_path}")

    work = tempfile.mkdtemp(prefix=".open-dubbing-tmp-", dir=out_dir)
    partial = os.path.join(work, "output.partial.mkv")
    try:
        prog.update(0.3)
        ocrop, dcrop = _parallel(token, [lambda t: detect_crop(tools, orig, t),
                                         lambda t: detect_crop(tools, dub, t)])
        log(f"crop: original {ocrop}, dub {dcrop}")

        # ------------------------------------------------------------ 2. scan
        prog.begin("scan")
        fr = [0.0, 0.0]
        wo = orig.duration / (orig.duration + dub.duration)

        def scan_progress(i: int):
            def f(x: float) -> None:
                fr[i] = x
                prog.update(wo * fr[0] + (1 - wo) * fr[1])
            return f

        Oraw, Traw = _parallel(token, [
            lambda t: scan_thumbnails(tools, orig, ocrop, FEATURE_FPS, opts.hwaccel, t, scan_progress(0), log),
            lambda t: scan_thumbnails(tools, dub, dcrop, FEATURE_FPS, opts.hwaccel, t, scan_progress(1), log)])
        log(f"thumbnails: original {len(Oraw)}, dub {len(Traw)}")

        # ------------------------------------------------------------ 3. match
        prog.begin("match")
        al = align(Oraw, Traw, FEATURE_FPS, token=token, on_progress=prog.update, log=log, ratio=opts.ratio)
        del Oraw, Traw

        # ------------------------------------------------------------ 4. exact cuts
        prog.begin("cuts")
        n_b = len(al.pieces) - 1
        snapped = 0
        for k in range(1, len(al.pieces)):
            tc, ok = snap_to_cut(tools, dub, al.pieces[k].dub_start, token)
            snapped += ok
            al.pieces[k - 1].dub_end = tc
            al.pieces[k].dub_start = tc
            prog.update(k / max(1, n_b))
        log(f"{n_b} join(s), {snapped} snapped to an exact picture cut")
        for p in al.pieces:
            rng = al.orig_range(p) if p.offset is not None else None
            log(f"  dub {p.dub_start:9.3f}-{p.dub_end:9.3f} -> "
                + (f"original {rng[0]:9.3f}-{rng[1]:9.3f} (match {p.score:.2f})" if rng else "not in original"))

        # ------------------------------------------------------------ 5. audio
        prog.begin("audio")
        o_raw, d_raw = os.path.join(work, "original.pcm"), os.path.join(work, "dub.pcm")
        af = [0.0, 0.0]

        def audio_progress(i: int):
            def f(x: float) -> None:
                af[i] = x
                prog.update(0.5 * (af[0] + af[1]))
            return f

        _parallel(token, [
            lambda t: A.extract_audio(tools, orig, o_raw, channels, t, audio_progress(0)),
            lambda t: A.extract_audio(tools, dub, d_raw, channels, t, audio_progress(1), ratio=al.ratio)])
        O = A.open_raw(o_raw, channels)
        T = A.open_raw(d_raw, channels)
        if len(O) == 0:
            raise MediaError("The original video's audio track is empty.")
        segs = A.plan_output(al, len(O), len(T))
        gain = A.level_gain(O, T, segs) if opts.level_match else 1.0
        log(f"gap volume gain {gain:.2f}")

        # ------------------------------------------------------------ 6. write
        prog.begin("write")
        lang = dub.audio_lang or "und"
        title = dub.language_name or "Dubbed"
        A.mux(tools, orig, channels, partial,
              lambda write: A.render(O, T, segs, write, gain, opts.fade_ms, token, prog.update),
              token, keep_original_audio=opts.keep_original_audio, language=lang, title=title,
              codec=opts.codec)
        total = len(O) / SR
        O = T = None              # release the memory maps before deleting the temp files
        os.replace(partial, out_path)
        coverage, gaps = _coverage(al, total)
        prog.finish()
        return JobResult(output_path=out_path, duration=total, dub_coverage=coverage, gaps=gaps,
                         ratio=al.ratio, elapsed=time.monotonic() - t_start, alignment=al)
    finally:
        _remove_tree(work)


def _remove_tree(path: str) -> None:
    for _ in range(5):                      # Windows may hold a file a moment after ffmpeg exits
        try:
            shutil.rmtree(path)
            return
        except FileNotFoundError:
            return
        except OSError:
            time.sleep(0.4)
    shutil.rmtree(path, ignore_errors=True)
