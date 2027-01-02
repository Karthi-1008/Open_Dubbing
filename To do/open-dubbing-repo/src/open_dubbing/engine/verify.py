"""Checking a finished video: file health, picture, sound, and an estimate of how well the dub is in sync.

What this can and cannot tell you
---------------------------------
* File, picture and sound checks are exact: the streams are read, decoded and measured.
* The sync check is an **estimate**. It compares the loudness pattern of the finished video's sound with the
  original's, window by window (music, effects, crowd noise and door slams move together, even when the
  speech is in another language). It does not look at lips. Dialogue-only scenes can be inconclusive, and the
  report says so instead of guessing.
* Parts of the film that use the original audio are in sync by construction; with the job's alignment at hand
  only the dubbed parts are measured.
"""
from __future__ import annotations

import json
import subprocess
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, List, Optional, Sequence, Tuple

import numpy as np

from .errors import MediaError
from .tools import CancelToken, Tools, drain, tail

PCM_RATE = 8000                  # audio is read as 8 kHz mono: enough for loudness patterns, tiny in memory
ENV_RATE = 20                    # loudness values per second (one per 50 ms)
HOP = PCM_RATE // ENV_RATE       # 400 samples

OK, WARN, FAIL, SKIP = "ok", "warn", "fail", "skipped"

SILENCE_DB = -80.0               # below this the signal is digital silence
SILENCE_MIN_S = 1.5              # silence this long in the middle of a film is probably a dropout
SYNC_WINDOW_S = 20               # length of one sync measurement
SYNC_STEP_S = 60                 # one measurement every minute
SYNC_MAX_LAG_S = 1.5             # offsets up to +-1.5 s are searched
SYNC_OK_S = 0.10                 # within +-100 ms counts as in sync
SYNC_MIN_CORR = 0.5              # below this a window is "inconclusive"
MATCH_WEAK = 0.65                # picture-match score below which a scene is flagged


# ============================================================================ result types
@dataclass
class Check:
    key: str
    title: str
    status: str                      # ok | warn | fail | skipped
    summary: str
    details: List[str] = field(default_factory=list)


@dataclass
class Marker:
    time: float                      # seconds on the film's timeline
    text: str
    level: str                       # warn | fail


@dataclass
class VerifyReport:
    path: str
    duration: float
    checks: List[Check]
    markers: List[Marker]
    map: List[Tuple[float, float, str]]       # (start, end, "dub" | "original"), empty if unknown
    score: int                               # 0..100, a single number for the gauge
    reference: str = ""
    deep: bool = False
    elapsed: float = 0.0

    @property
    def verdict(self) -> str:
        """'pass' | 'warn' | 'fail'"""
        st = [c.status for c in self.checks]
        if FAIL in st:
            return "fail"
        if WARN in st:
            return "warn"
        return "pass"

    @property
    def headline(self) -> str:
        return {"pass": "Looks good", "warn": "Worth a look", "fail": "Problems found"}[self.verdict]

    def to_text(self) -> str:
        sym = {OK: "OK  ", WARN: "WARN", FAIL: "FAIL", SKIP: "SKIP"}
        lines = [f"Open Dubbing check: {self.headline} ({self.score}/100)",
                 f"File: {self.path}"]
        if self.reference:
            lines.append(f"Compared with: {self.reference}")
        lines.append("")
        for c in self.checks:
            lines.append(f"[{sym[c.status]}] {c.title}: {c.summary}")
            lines += [f"         {d}" for d in c.details]
        if self.markers:
            lines += ["", "Places to look at:"]
            lines += [f"  {fmt_time(m.time)}  {m.text}" for m in self.markers]
        lines += ["", "The sync result is an estimate from sound patterns, not from the lips."]
        return "\n".join(lines)


def fmt_time(t: float) -> str:
    t = max(0, int(round(t)))
    h, m, s = t // 3600, t % 3600 // 60, t % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


# ============================================================================ pure helpers (no ffmpeg)
def rms_to_db(rms: np.ndarray) -> np.ndarray:
    """RMS values on the int16 scale -> dB relative to full scale, floored at -100 dB."""
    db = 20.0 * np.log10(np.maximum(rms, 1e-3) / 32768.0)
    return np.maximum(db, -100.0).astype(np.float32)


def silence_runs(env_db: np.ndarray, threshold: float = SILENCE_DB, min_s: float = SILENCE_MIN_S,
                 edge_s: float = 3.0) -> List[Tuple[float, float]]:
    """(start, end) seconds of digital silence at least ``min_s`` long, ignoring the first and last ``edge_s``."""
    quiet = env_db < threshold
    runs: List[Tuple[float, float]] = []
    n = len(quiet)
    i = 0
    while i < n:
        if not quiet[i]:
            i += 1
            continue
        j = i
        while j < n and quiet[j]:
            j += 1
        a, b = i / ENV_RATE, j / ENV_RATE
        if b - a >= min_s and a > edge_s and b < n / ENV_RATE - edge_s:
            runs.append((a, b))
        i = j
    return runs


@dataclass
class SyncWindow:
    t: float                         # window start, seconds
    shift_s: float                   # how much LATER the finished video's sound is than the reference (<0 = earlier)
    corr: float                      # best correlation (-1..1)
    conclusive: bool
    in_sync: bool


def estimate_sync(out_db: np.ndarray, ref_db: np.ndarray, window_s: int = SYNC_WINDOW_S,
                  step_s: int = SYNC_STEP_S, max_lag_s: float = SYNC_MAX_LAG_S,
                  ranges: Optional[Sequence[Tuple[float, float]]] = None,
                  min_std: float = 2.0) -> List[SyncWindow]:
    """Measure the timing offset between two loudness envelopes (both on the same film timeline).

    For each window the reference is slid over +-``max_lag_s`` and the lag with the best normalised
    correlation is taken. Windows where either envelope is flat are skipped. With ``ranges`` (seconds that
    carry dub audio) only windows mostly inside those ranges are measured.
    """
    from numpy.lib.stride_tricks import sliding_window_view

    win = int(window_s * ENV_RATE)
    step = max(1, int(step_s * ENV_RATE))
    lag = int(max_lag_s * ENV_RATE)
    n = min(len(out_db), len(ref_db))
    res: List[SyncWindow] = []
    if n < win + 2 * lag + 1:
        return res
    for s in range(lag, n - win - lag, step):
        if ranges is not None:
            t0, t1 = s / ENV_RATE, (s + win) / ENV_RATE
            inside = sum(max(0.0, min(t1, b) - max(t0, a)) for a, b in ranges)
            if inside < 0.6 * (t1 - t0):
                continue
        x = out_db[s:s + win].astype(np.float64)
        sx = x.std()
        if sx < min_std:
            continue
        seg = ref_db[s - lag:s + win + lag].astype(np.float64)
        Y = sliding_window_view(seg, win)[:2 * lag + 1]          # row k = reference shifted by k - lag
        my = Y.mean(axis=1, keepdims=True)
        sy = Y.std(axis=1, keepdims=True)
        sy[sy < 1e-6] = np.inf                                   # flat reference window -> correlation 0
        corr = (((Y - my) / sy) @ ((x - x.mean()) / sx)) / win
        k = int(np.argmax(corr))
        best = float(corr[k])
        lag_frames = k - lag                                     # >0: the event is later in the reference
        conclusive = best >= SYNC_MIN_CORR
        shift = -lag_frames / ENV_RATE                           # >0: the finished video is later than the original
        res.append(SyncWindow(s / ENV_RATE, shift, best, conclusive,
                              conclusive and abs(shift) <= SYNC_OK_S + 1e-9))
    return res


def dub_ranges_from_alignment(al, total: float) -> List[Tuple[float, float]]:
    """Seconds of the film (original timeline) that carry dub audio, merged and sorted."""
    raw = sorted((max(0.0, a), min(total, b)) for a, b in (al.orig_range(p) for p in al.segments))
    merged: List[List[float]] = []
    for a, b in raw:
        if b - a <= 0.05:
            continue
        if merged and a <= merged[-1][1] + 0.04:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return [(a, b) for a, b in merged]


def build_map(ranges: Sequence[Tuple[float, float]], total: float) -> List[Tuple[float, float, str]]:
    """Alternating dub / original stretches covering 0..total, for the result strip."""
    out: List[Tuple[float, float, str]] = []
    pos = 0.0
    for a, b in ranges:
        if a > pos + 0.04:
            out.append((pos, a, "original"))
        out.append((max(a, pos), b, "dub"))
        pos = b
    if total > pos + 0.04:
        out.append((pos, total, "original"))
    return out


def score_from(checks: Sequence[Check]) -> int:
    s = 100
    for c in checks:
        if c.status == FAIL:
            s -= 40
        elif c.status == WARN:
            s -= 12
    return max(0, min(100, s))


# ============================================================================ ffmpeg-backed steps
@dataclass
class _AudioStats:
    env_db: np.ndarray
    seconds: float
    clipped_share: float


def _sub(cb: Optional[Callable[[float, str], None]], lo: float, hi: float, label: str):
    def f(x: float) -> None:
        if cb:
            cb(lo + (hi - lo) * min(1.0, max(0.0, x)), label)
    return f


def _read_envelope(tools: Tools, path: str, token: CancelToken, duration: float,
                   on_progress: Callable[[float], None]) -> _AudioStats:
    """First audio track -> 8 kHz mono -> loudness every 50 ms. Memory stays tiny, whatever the length."""
    args = tools.ffmpeg_args("-i", path, "-map", "0:a:0", "-vn", "-sn", "-dn", "-ac", "1",
                             "-ar", str(PCM_RATE), "-f", "s16le", "-")
    token.check()
    proc = tools.popen(args, token, stdout=subprocess.PIPE)
    err: list = []
    th = threading.Thread(target=drain, args=(proc.stderr, err), daemon=True)
    th.start()
    rms_parts: List[np.ndarray] = []
    carry = b""
    rest = np.zeros(0, np.int16)
    samples = 0
    clipped = 0
    try:
        while True:
            data = proc.stdout.read(PCM_RATE * 2 * 30)
            if not data:
                break
            data = carry + data
            use = len(data) // 2 * 2
            carry = data[use:]
            x = np.concatenate([rest, np.frombuffer(data[:use], np.int16)])
            samples += use // 2
            clipped += int(np.count_nonzero(np.abs(x[len(rest):].astype(np.int32)) >= 32000))
            n = len(x) // HOP
            if n:
                fr = x[:n * HOP].reshape(n, HOP).astype(np.float32)
                rms_parts.append(np.sqrt((fr * fr).mean(axis=1)))
            rest = x[n * HOP:]
            on_progress(min(1.0, samples / PCM_RATE / max(duration, 1.0)))
        proc.wait()
    finally:
        token.unregister(proc)
        th.join(timeout=5)
    token.check()
    if proc.returncode != 0 or not rms_parts:
        raise MediaError("The audio of this video could not be read.", tail(err))
    env = rms_to_db(np.concatenate(rms_parts))
    return _AudioStats(env, samples / PCM_RATE, clipped / max(samples, 1))


def _ffprobe(tools: Tools, path: str, token: CancelToken) -> dict:
    rc, out, err = tools.run([tools.ffprobe, "-v", "error", "-show_streams", "-show_format", "-of", "json", path],
                             token)
    if rc != 0:
        raise MediaError("This file could not be opened as a video.", err.decode("utf-8", "replace"))
    try:
        return json.loads(out.decode("utf-8", "replace"))
    except ValueError as e:
        raise MediaError("This file could not be read.", str(e)) from e


def _num(x, default: float = 0.0) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


def _check_file(j: dict) -> Tuple[Check, float, float, float]:
    """Streams present? Returns (check, container duration, video start, audio start)."""
    streams = j.get("streams", [])
    fmt = j.get("format", {})
    vids = [s for s in streams if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")]
    auds = [s for s in streams if s.get("codec_type") == "audio"]
    dur = _num(fmt.get("duration"))
    det: List[str] = []
    status = OK
    if not vids:
        return Check("file", "File", FAIL, "There is no video picture in this file."), dur, 0.0, 0.0
    if not auds:
        return Check("file", "File", FAIL, "There is no audio track in this file."), dur, 0.0, 0.0
    v, a = vids[0], auds[0]
    lang = (a.get("tags") or {}).get("language", "")
    det.append(f"Video: {v.get('codec_name', '?')}, {v.get('width', '?')}×{v.get('height', '?')}")
    det.append(f"Audio: {a.get('codec_name', '?')}, {a.get('channels', '?')} ch, "
               f"{a.get('sample_rate', '?')} Hz, language {lang or 'not tagged'}")
    if len(auds) > 1:
        det.append(f"{len(auds)} audio tracks in total (the first one is checked)")
    if dur <= 0:
        status = WARN
        det.append("The file does not state its length.")
    if lang in ("", "und"):
        det.append("The audio track has no language tag.")
    summary = f"{len(vids)} video and {len(auds)} audio track(s), {fmt_time(dur)} long"
    return (Check("file", "File", status, summary, det), dur, _num(v.get("start_time")), _num(a.get("start_time")))


def _check_picture(tools: Tools, path: str, deep: bool, token: CancelToken) -> Check:
    """Decode the picture and count errors. Quick mode reads key frames only; deep mode every frame."""
    pre = [] if deep else ["-skip_frame", "nokey"]
    args = tools.ffmpeg_args(*pre, "-i", path, "-map", "0:v:0", "-an", "-sn", "-dn",
                             *tools.passthrough_args(), "-f", "null", "-")
    rc, _, err = tools.run(args, token, capture_stdout=False)
    lines = [ln.strip() for ln in err.decode("utf-8", "replace").splitlines() if ln.strip()]
    what = "every frame" if deep else "the key frames"
    if rc != 0 and not lines:
        return Check("picture", "Picture", FAIL, "The picture could not be decoded.")
    if not lines:
        return Check("picture", "Picture", OK, f"{what.capitalize()} decoded without errors.")
    status = WARN if len(lines) <= 5 else FAIL
    return Check("picture", "Picture", status, f"{len(lines)} decoding message(s) while reading {what}.",
                 lines[:6] + (["…"] if len(lines) > 6 else []))


def _check_audio(stats: _AudioStats, container_s: float, v_start: float, a_start: float,
                 markers: List[Marker]) -> Tuple[Check, Check]:
    """Audio health and audio/video length agreement."""
    det: List[str] = []
    status = OK
    runs = silence_runs(stats.env_db)
    for a, b in runs[:8]:
        markers.append(Marker(a, f"Digital silence for {b - a:.1f} s (a possible audio dropout)", "warn"))
    if runs:
        status = WARN
        det.append(f"{len(runs)} stretch(es) of digital silence of {SILENCE_MIN_S:g} s or more.")
    if stats.clipped_share > 0.002:
        status = WARN
        det.append(f"{stats.clipped_share * 100:.2f}% of the samples are at full volume (possible clipping).")
    loud = stats.env_db[stats.env_db > -70]
    if len(loud):
        det.append(f"Typical level {float(np.median(loud)):.0f} dBFS, loudest {float(loud.max()):.0f} dBFS.")
    summary = "No dropouts or clipping found." if status == OK else "Something in the sound looks odd."
    audio_check = Check("audio", "Audio", status, summary, det)

    diff = stats.seconds - container_s if container_s > 0 else 0.0
    det2 = [f"Audio {fmt_time(stats.seconds)} long, whole file {fmt_time(container_s)} long."]
    st2 = OK
    summary2 = "Picture and sound end together."
    if abs(diff) > 2.0:
        st2, summary2 = FAIL, f"The sound is {abs(diff):.1f} s {'longer' if diff > 0 else 'shorter'} than the file."
    elif abs(diff) > 0.4:
        st2, summary2 = WARN, f"The sound is {abs(diff):.1f} s {'longer' if diff > 0 else 'shorter'} than the file."
    start_gap = a_start - v_start
    if abs(start_gap) > 0.1:
        det2.append(f"The audio track starts {start_gap * 1000:+.0f} ms after the picture.")
        if st2 == OK:
            st2, summary2 = WARN, "Sound and picture start at different times."
    length_check = Check("length", "Picture and sound together", st2, summary2, det2)
    return audio_check, length_check


def _check_matching(al, markers: List[Marker]) -> Check:
    """Use the job's own picture-match scores: how sure was the matching for every dub piece?"""
    scores: List[float] = []
    for p in al.pieces:
        if getattr(p, "offset", None) is None:
            continue
        sc = float(getattr(p, "score", 0.0))
        scores.append(sc)
        if sc < MATCH_WEAK:
            a, b = al.orig_range(p)
            markers.append(Marker(max(0.0, a), f"Weak picture match ({sc:.2f}) for {fmt_time(b - a)} of the film",
                                  "warn"))
    if not scores:
        return Check("match", "Scene matching", SKIP, "No matched scenes to rate.")
    weak = sum(1 for s in scores if s < MATCH_WEAK)
    det = [f"{len(scores)} matched piece(s); lowest score {min(scores):.2f}, average {sum(scores) / len(scores):.2f}."]
    if weak:
        return Check("match", "Scene matching", WARN, f"{weak} piece(s) were matched with low confidence.", det)
    return Check("match", "Scene matching", OK, "Every piece was matched to the picture with confidence.", det)


def _check_sync(out: _AudioStats, ref: _AudioStats, ranges: Optional[Sequence[Tuple[float, float]]],
                markers: List[Marker]) -> Check:
    title = "Lip sync (estimate)"
    if abs(out.seconds - ref.seconds) > 5.0:
        return Check("sync", title, SKIP,
                     "The two files have different lengths, so their sounds can't be laid on top of each other.")
    if ranges is not None and not ranges:
        return Check("sync", title, SKIP, "No part of this film carries dub audio.")
    wins = estimate_sync(out.env_db, ref.env_db, ranges=ranges)
    done = [w for w in wins if w.conclusive]
    where = "in the dubbed parts" if ranges is not None else "across the film"
    if len(done) < 3:
        return Check("sync", title, SKIP,
                     "Too little music or effects in common to measure the timing (typical for dialogue-only films).",
                     [f"{len(wins)} window(s) measured {where}, {len(done)} conclusive."])
    off = [w for w in done if not w.in_sync]
    shifts = sorted(w.shift_s for w in done)
    med = shifts[len(shifts) // 2]
    det = [f"{len(done)} of {len(wins)} windows measured {where} were conclusive; "
           f"{len(done) - len(off)} within ±{int(SYNC_OK_S * 1000)} ms.",
           f"Typical offset {med * 1000:+.0f} ms.",
           "Estimated from music and effects timing, not from the lips."]
    for w in off[:12]:
        markers.append(Marker(w.t, f"Sound seems {abs(w.shift_s) * 1000:.0f} ms "
                                   f"{'late' if w.shift_s > 0 else 'early'}", "warn"))
    share = len(off) / len(done)
    if share >= 0.4:
        return Check("sync", title, FAIL, f"{len(off)} of {len(done)} measurements are out of step.", det)
    if share > 0.15 or abs(med) > 0.25:
        return Check("sync", title, WARN, f"{len(off)} of {len(done)} measurements are out of step.", det)
    return Check("sync", title, OK, "Dub timing agrees with the original's sound.", det)


# ============================================================================ the whole check
def verify(tools: Tools, path: str, reference: Optional[str] = None, alignment=None, deep: bool = False,
           token: Optional[CancelToken] = None, on_progress: Optional[Callable[[float, str], None]] = None,
           log: Optional[Callable[[str], None]] = None) -> VerifyReport:
    """Check ``path``. ``reference`` (the original video) enables the sync estimate; ``alignment`` (from a job)
    limits that estimate to the dubbed parts and adds the scene-matching check. Nothing is written to disk."""
    t0 = time.monotonic()
    token = token or CancelToken()
    log = log or (lambda s: None)
    checks: List[Check] = []
    markers: List[Marker] = []

    j = _ffprobe(tools, path, token)
    file_check, dur, v_start, a_start = _check_file(j)
    checks.append(file_check)
    if file_check.status == FAIL:
        return VerifyReport(path, dur, checks, markers, [], score_from(checks), reference or "", deep,
                            time.monotonic() - t0)
    if on_progress:
        on_progress(0.04, "Reading the file")

    checks.append(_check_picture(tools, path, deep, token))
    if on_progress:
        on_progress(0.5, "Listening to the sound")

    out = _read_envelope(tools, path, token, dur, _sub(on_progress, 0.5, 0.8, "Listening to the sound"))
    audio_check, length_check = _check_audio(out, dur, v_start, a_start, markers)
    checks += [audio_check, length_check]

    ranges = None
    vmap: List[Tuple[float, float, str]] = []
    if alignment is not None:
        try:
            ranges = dub_ranges_from_alignment(alignment, out.seconds)
            vmap = build_map(ranges, out.seconds)
            checks.append(_check_matching(alignment, markers))
        except (AttributeError, TypeError) as e:       # an unexpected alignment object must not break the check
            log(f"alignment not usable for the report: {e}")
            ranges, vmap = None, []

    if reference:
        ref = _read_envelope(tools, reference, token, dur, _sub(on_progress, 0.8, 0.97, "Comparing with the original"))
        checks.append(_check_sync(out, ref, ranges, markers))
    else:
        checks.append(Check("sync", "Lip sync (estimate)", SKIP,
                            "Add the original video to estimate the sync."))

    markers.sort(key=lambda m: m.time)
    if on_progress:
        on_progress(1.0, "Done")
    return VerifyReport(path, out.seconds, checks, markers, vmap, score_from(checks), reference or "", deep,
                        time.monotonic() - t0)
