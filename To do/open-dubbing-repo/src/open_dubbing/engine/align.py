"""Locating every piece of the dubbed video inside the original, from thumbnails alone.

Terminology
  O         thumbnails of the original, one row per 1/F second
  T         thumbnails of the dub, resampled onto the "stretched" timeline s = r * t,
            where r is the speed ratio (1.0 normally, 1.0427 for a 25 fps PAL speed-up)
  offset d  dub sample m corresponds to original sample m + d

Steps
  1. Detect the speed ratio by trying the usual ones on long windows.
  2. Coarse search (8 s windows at 2.5 fps) over the whole original -> candidate offsets.
  3. A Viterbi path picks, for every dub sample, one offset or "not in the original".
     Moving to a LATER offset (a cut in the dub) is cheap; moving BACK is expensive.
  4. Weak or out-of-order stretches are searched again (short pieces between cuts).
  5. Each piece's offset is refined to a fraction of a sample.
Pure numpy: no ffmpeg here, so it is fully unit-testable.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable, List, Optional

import numpy as np

from .errors import MatchError
from .features import THUMB
from .tools import CancelToken

SR = 48000
FLAT_STD = 3.0            # thumbnails with less pixel std-dev carry no information (black, fades)
COARSE_STEP = 4           # coarse search uses every 4th thumbnail
CAND_RATIOS = [1.0, 25 / (24000 / 1001), (24000 / 1001) / 25, 25 / 24, 24 / 25]
MATCH_THR = 0.5           # thumbnail correlation above this counts as "same picture"
SWITCH_PENALTY = 4.0      # cost of a cut in the Viterbi path (about 1 s of evidence)
BACK_PENALTY = 3 * SWITCH_PENALTY


@dataclass
class Piece:
    """A stretch of the dub. ``offset`` is None when it is not in the original."""
    dub_start: float          # seconds, dub timeline
    dub_end: float
    offset: Optional[float]   # seconds: original_time = ratio * dub_time + offset
    score: float = 0.0


@dataclass
class Alignment:
    ratio: float
    pieces: List[Piece] = field(default_factory=list)

    @property
    def segments(self) -> List[Piece]:
        return [p for p in self.pieces if p.offset is not None]

    def orig_range(self, p: Piece):
        return self.ratio * p.dub_start + p.offset, self.ratio * p.dub_end + p.offset


# --------------------------------------------------------------------------- basics
def normalize(x: np.ndarray):
    """Rows -> zero mean, unit norm (dot product == correlation). Flat rows -> zeros."""
    x = x.astype(np.float32, copy=True)
    x -= x.mean(1, keepdims=True)
    sd = np.sqrt((x * x).mean(1))
    ok = sd >= FLAT_STD
    x /= (np.maximum(sd, 1e-6) * math.sqrt(x.shape[1]))[:, None]
    x[~ok] = 0
    return x, ok


def coarsen(raw: np.ndarray) -> np.ndarray:
    n = len(raw)
    h = THUMB // 2
    return raw.reshape(n, h, 2, h, 2).astype(np.float32).mean((2, 4)).reshape(n, h * h)


def stretch_index(n: int, r: float) -> np.ndarray:
    """Index into dub thumbnails for each step of the stretched timeline s = r * t."""
    m = int(math.floor((n - 1) * r)) + 1
    return np.clip(np.rint(np.arange(m) / r).astype(np.int64), 0, n - 1)


def quantize_ratio(r: float) -> float:
    """Make the ratio exactly reproducible by ffmpeg's asetrate (integer sample rate)."""
    if abs(r - 1) < 1e-9:
        return 1.0
    return SR / round(SR / r)


class Seq:
    """Normalised fine + coarse thumbnails of one timeline."""

    def __init__(self, raw: np.ndarray):
        self.n, self.ok = normalize(raw)
        self.c, self.cok = normalize(coarsen(raw[::COARSE_STEP]))
        self.len = len(raw)


# --------------------------------------------------------------------------- search
def diag_scores(rows, ok, targetT, M):
    """mean_i rows[i] . target[k+i] for every k in [0, M)."""
    S = rows @ targetT
    acc = np.zeros(M, np.float32)
    for i in range(len(rows)):
        if ok[i]:
            acc += S[i, i:i + M]
    return acc / max(1, int(ok.sum()))


def coarse_search(T: Seq, O: Seq, L, step, starts=None, token: Optional[CancelToken] = None,
                  on_progress: Optional[Callable[[float], None]] = None):
    N = len(O.c)
    M = N - L + 1
    if M < 1:
        return []
    OcT = np.ascontiguousarray(O.c.T)
    excl = max(3, L // 3)
    out = []
    starts = list(range(0, len(T.c) - L + 1, step)) if starts is None else list(starts)
    for k_i, w0 in enumerate(starts):
        if token is not None and k_i % 32 == 0:
            token.check()
            if on_progress and starts:
                on_progress(k_i / len(starts))
        ok = T.cok[w0:w0 + L]
        if ok.sum() < L * 0.6:
            continue
        acc = diag_scores(T.c[w0:w0 + L], ok, OcT, M)
        k = int(acc.argmax())
        b = float(acc[k])
        lo, hi = max(0, k - excl), min(M, k + excl + 1)
        acc[lo:hi] = -9
        sec = float(acc.max()) if (hi - lo) < M else -1.0
        out.append((w0, k - w0, b, b - sec))
    return out


def window_score(T: Seq, O: Seq, s0, L, d) -> float:
    i0 = s0 + d
    if i0 < 0 or i0 + L > len(O.n) or s0 < 0 or s0 + L > len(T.n):
        return -9.0
    ok = T.ok[s0:s0 + L] & O.ok[i0:i0 + L]
    if ok.sum() < 3:
        return -9.0
    a = T.n[s0:s0 + L][ok]
    b = O.n[i0:i0 + L][ok]
    return float((a * b).sum() / ok.sum())


def fine_matches(T: Seq, O: Seq, coarse, F):
    out = []
    for w0, dc, b, margin in coarse:
        if b < 0.55 or margin < 0.04:
            continue
        s0 = w0 * COARSE_STEP
        L = min(int(8 * F), len(T.n) - s0)
        best = (-9.0, None)
        for d in range(dc * COARSE_STEP - COARSE_STEP - 2, dc * COARSE_STEP + COARSE_STEP + 3):
            sc = window_score(T, O, s0, L, d)
            if sc > best[0]:
                best = (sc, d)
        if best[1] is not None and best[0] >= 0.6:
            out.append((s0 + L / 2, best[1], best[0]))
    out.sort()
    return out


def estimate_slope(fine, F) -> float:
    """Shared drift (offset change per sample) inside runs of steady offset."""
    if len(fine) < 5:
        return 0.0
    runs, cur = [], [fine[0]]
    for p in fine[1:]:
        if abs(p[1] - cur[-1][1]) <= 3:
            cur.append(p)
        else:
            runs.append(cur)
            cur = [p]
    runs.append(cur)
    num = den = 0.0
    for run in runs:
        if len(run) < 5 or run[-1][0] - run[0][0] < 60 * F:
            continue
        s = np.array([p[0] for p in run], float)
        d = np.array([p[1] for p in run], float)
        s -= s.mean()
        d -= d.mean()
        num += (s * d).sum()
        den += (s * s).sum()
    return num / den if den > 0 else 0.0


def pick_ratio(Traw, O: Seq, F, log: Callable[[str], None], token: Optional[CancelToken] = None) -> float:
    """Try the usual speed ratios on long windows (40 s for a film, shorter for short clips):
    at the wrong speed the picture drifts out of step within a window, at the right one it
    stays matched."""
    win_s = min(40.0, max(12.0, len(Traw) / F / 8))
    L = int(round(win_s * F / COARSE_STEP))
    results = []
    for r in CAND_RATIOS:
        rq = quantize_ratio(r)
        T = Seq(Traw[stretch_index(len(Traw), rq)])
        nwin = len(T.c) - L
        if nwin <= 0 or len(O.c) < L:
            continue
        starts = np.linspace(0, nwin, num=min(40, max(1, nwin // (L // 2))), dtype=int)
        res = coarse_search(T, O, L, 1, starts=starts, token=token)
        if not res:
            continue
        score = float(np.percentile([x[2] for x in res], 75))
        results.append((score, rq))
        log(f"speed ratio {rq:.5f}: picture match {score:.3f}")
    if not results:
        return 1.0
    results.sort(reverse=True)
    best = results[0]
    base = next((s for s, r in results if r == 1.0), -9)
    if best[1] != 1.0 and best[0] - base < 0.01:
        return 1.0
    return best[1]


def emissions(T: Seq, O: Seq, cands):
    n = len(T.n)
    E = np.zeros((n, len(cands) + 1), np.float32)       # last column = "not in original"
    t = np.arange(n)
    for j, d in enumerate(cands):
        i = t + d
        valid = (i >= 0) & (i < len(O.n))
        e = np.full(n, -1.0, np.float32)
        tv, iv = t[valid], i[valid]
        sim = np.zeros(len(tv), np.float32)
        CH = 20000
        for c in range(0, len(tv), CH):
            sim[c:c + CH] = np.einsum("ij,ij->i", T.n[tv[c:c + CH]], O.n[iv[c:c + CH]])
        to, oo = T.ok[tv], O.ok[iv]
        e[valid] = np.where(to & oo, sim - MATCH_THR, 0.0)
        E[:, j] = e
    return E


def viterbi(E, penalty, back_penalty, token: Optional[CancelToken] = None,
            on_progress: Optional[Callable[[float], None]] = None):
    """Best path. Columns 0..K-1 = candidate offsets (ascending), column K = 'not in original'.
    Jumping to a LATER offset costs ``penalty``; jumping BACK costs ``back_penalty``."""
    n, K1 = E.shape
    K = K1 - 1
    back = np.empty((n, K1), np.int16 if K1 < 32000 else np.int32)
    score = E[0].astype(np.float64)
    idx = np.arange(K)
    back[0] = np.arange(K1)
    for t in range(1, n):
        sm = score[:K]
        su = score[K]
        pre = np.maximum.accumulate(sm)
        pre_i = np.maximum.accumulate(np.where(sm == pre, idx, 0))
        rs = sm[::-1]
        rcm = np.maximum.accumulate(rs)
        suf = rcm[::-1]
        suf_i = (K - 1 - np.maximum.accumulate(np.where(rs == rcm, idx, 0)))[::-1]
        opts = np.stack([sm, pre - penalty, suf - back_penalty, np.full(K, su - penalty)])
        ch = opts.argmax(0)
        src = np.choose(ch, [idx, pre_i, suf_i, np.full(K, K)])
        new = np.empty(K1)
        new[:K] = opts[ch, idx]
        jm = int(sm.argmax())
        if sm[jm] - penalty > su:
            new[K] = sm[jm] - penalty
            bu = jm
        else:
            new[K] = su
            bu = K
        back[t, :K] = src
        back[t, K] = bu
        score = new + E[t]
        if t % 4096 == 0:
            score -= score.max()
            if token is not None:
                token.check()
            if on_progress:
                on_progress(t / n)
    path = np.empty(n, np.int64)
    path[-1] = int(score.argmax())
    for t in range(n - 1, 0, -1):
        path[t - 1] = back[t, path[t]]
    return path


def path_runs(path):
    runs = []
    a = 0
    for t in range(1, len(path) + 1):
        if t == len(path) or path[t] != path[a]:
            runs.append([a, t, int(path[a])])
            a = t
    return runs


def suspect_stretches(E, runs, UNM, F):
    """Stretches that are unplaced, out of order, or matched clearly worse than their
    surroundings (typically a short piece between two cuts glued to a neighbour)."""
    out = []
    w = max(1, int(F))
    ker = np.ones(w, np.float32) / w
    for k, (a, b, st) in enumerate(runs):
        if b - a < 1.5 * F:
            continue
        if st == UNM:
            out.append((a, b, k))
            continue
        if b - a < 90 * F and ((k > 0 and runs[k - 1][2] != UNM and runs[k - 1][2] > st) or
                               (k + 1 < len(runs) and runs[k + 1][2] != UNM and runs[k + 1][2] < st)):
            out.append((a, b, k))
            continue
        sm = np.convolve(E[a:b, st] + MATCH_THR, ker, mode="same")
        ref = float(np.percentile(sm, 90))
        weak = (sm < ref - 0.15) & (sm < 0.9)
        i = 0
        while i < len(weak):
            if weak[i]:
                j = i
                while j < len(weak) and weak[j]:
                    j += 1
                if j - i >= 1.5 * F:
                    out.append((a + i, a + j, k))
                i = j
            else:
                i += 1
    return out


def search_suspects(T: Seq, O: Seq, E, runs, cands, UNM, F):
    """Search the original again for every suspect stretch; return new candidate offsets."""
    new = []
    for a, b, k in suspect_stretches(E, runs, UNM, F):
        if T.ok[a:b].mean() < 0.5:
            continue
        ds = [cands[runs[kk][2]] for kk in (k - 1, k, k + 1)
              if 0 <= kk < len(runs) and runs[kk][2] != UNM]
        lo = (min(ds) - 90 * F) if ds else -len(T.n)
        hi = (max(ds) + 360 * F) if ds else len(O.n)
        L = int(min(b - a, 30 * F))
        s0 = a + (b - a - L) // 2
        d_lo = int(max(lo, -s0))
        d_hi = int(min(hi, len(O.n) - L - s0))
        if d_hi < d_lo:
            continue
        M = d_hi - d_lo + 1
        seg = O.n[s0 + d_lo: s0 + d_hi + L]
        acc = diag_scores(T.n[s0:s0 + L], T.ok[s0:s0 + L], np.ascontiguousarray(seg.T), M)
        cur = window_score(T, O, s0, L, cands[runs[k][2]]) if runs[k][2] != UNM else -1.0
        kk = int(acc.argmax())
        if float(acc[kk]) >= 0.7 and float(acc[kk]) >= cur + 0.08:
            new.append(int(d_lo + kk))
        # best place that keeps the film in order (between the neighbouring pieces)
        prev_d = next((cands[runs[j][2]] for j in range(k - 1, -1, -1) if runs[j][2] != UNM), None)
        next_d = next((cands[runs[j][2]] for j in range(k + 1, len(runs)) if runs[j][2] != UNM), None)
        if prev_d is not None and next_d is not None and next_d >= prev_d:
            i0 = max(0, prev_d - int(F) - d_lo)
            i1 = min(M, next_d + int(F) - d_lo + 1)
            if i1 > i0:
                kk = i0 + int(acc[i0:i1].argmax())
                if float(acc[kk]) >= 0.6:       # in-order placement is a strong prior
                    new.append(int(d_lo + kk))
    return sorted(set(new) - set(cands))


def recenter(T: Seq, O: Seq, a, b, d, radius=8):
    """Best whole-sample offset near ``d`` for the piece [a, b). A piece's offset can come from a
    search window that straddled a cut; this pulls it onto the true peak before refining."""
    e = min(5, max(1, (b - a) // 4))
    s0, L = a + e, (b - e) - (a + e)
    if L < 5:
        return d
    best = (window_score(T, O, s0, L, d), d)
    for dd in range(d - radius, d + radius + 1):
        sc = window_score(T, O, s0, L, dd)
        if sc > best[0] + 1e-4:
            best = (sc, dd)
    return best[1]


def refine_offset(T: Seq, O: Seq, a, b, d):
    """Sub-sample offset by matching against linearly interpolated original thumbnails.

    Only the clear inliers of the piece are used: the edges are trimmed (they may still hold
    a frame of the neighbouring piece) and frames that don't match at ``d`` are ignored."""
    e = min(5, max(2, (b - a) // 4))
    idx = np.arange(a + e, b - e)
    if len(idx) > 4000:
        idx = idx[np.linspace(0, len(idx) - 1, 4000).astype(int)]
    idx = idx[(idx + d - 3 >= 0) & (idx + d + 4 < len(O.n))]
    if len(idx) == 0:
        return float(d), 0.0
    m = T.ok[idx].copy()
    for k in range(-2, 4):
        m &= O.ok[idx + d + k]
    idx = idx[m]
    if len(idx) < 5:
        return float(d), 0.0
    sim0 = np.einsum("ij,ij->i", T.n[idx], O.n[idx + d])
    keep = sim0 >= max(0.6, float(np.median(sim0)) - 0.1)
    if keep.sum() >= 5:
        idx = idx[keep]
    Tm = T.n[idx]
    best = (-9.0, 0.0)
    for f in np.arange(-2.0, 2.0001, 0.05):
        pos = idx + d + f
        i0 = np.floor(pos).astype(np.int64)
        w = (pos - i0).astype(np.float32)[:, None]
        Of = O.n[i0] * (1 - w) + O.n[i0 + 1] * w
        nrm = np.linalg.norm(Of, axis=1)
        sc = float(((Tm * Of).sum(1) / np.maximum(nrm, 1e-6)).mean())
        if sc > best[0]:
            best = (sc, float(f))
    return d + best[1], best[0]


# --------------------------------------------------------------------------- driver
def align(Oraw: np.ndarray, Traw: np.ndarray, F: int, *, token: Optional[CancelToken] = None,
          on_progress: Optional[Callable[[float], None]] = None,
          log: Optional[Callable[[str], None]] = None, ratio: Optional[float] = None) -> Alignment:
    """Find where every part of the dub (thumbnails ``Traw``) sits in the original (``Oraw``)."""
    log = log or (lambda s: None)
    prog = on_progress or (lambda f: None)

    def check():
        if token is not None:
            token.check()

    if len(Oraw) < 5 * F or len(Traw) < 5 * F:
        raise MatchError("One of the videos is too short to match (less than 5 seconds).")
    O = Seq(Oraw)
    if ratio:
        r = quantize_ratio(ratio)
    else:
        r = pick_ratio(Traw, O, F, log, token)
    prog(0.15)
    L = int(round(8 * F / COARSE_STEP))
    step = max(1, int(round(4 * F / COARSE_STEP)))
    fine: list = []
    T = None
    for it in range(4):
        check()
        T = Seq(Traw[stretch_index(len(Traw), r)])
        coarse = coarse_search(T, O, L, step, token=token,
                               on_progress=lambda f: prog(0.15 + 0.35 * f) if it == 0 else None)
        fine = fine_matches(T, O, coarse, F)
        slope = estimate_slope(fine, F)
        if ratio or abs(slope) < 1.5e-5 or it == 3:
            break
        r = quantize_ratio(r * (1 + slope))
        log(f"speed drift detected, ratio refined to {r:.6f}")
    if abs(r - 1) > 1e-9:
        log(f"dub plays at a different speed: ratio {r:.5f} (corrected, pitch too)")
    if not fine:
        raise MatchError("These two videos don't seem to be the same film: no scene of the dubbed "
                         "video could be found in the original.")
    prog(0.55)

    cands = sorted(set(d for _, d, _ in fine))
    log(f"{len(fine)} matching windows, {len(cands)} candidate offsets")
    runs, UNM = [], len(cands)
    for it in range(4):
        check()
        UNM = len(cands)
        E = emissions(T, O, cands)
        path = viterbi(E, SWITCH_PENALTY, BACK_PENALTY, token,
                       on_progress=lambda f: prog(0.55 + 0.3 * f) if it == 0 else None)
        runs = path_runs(path)
        extra = search_suspects(T, O, E, runs, cands, UNM, F)
        if not extra:
            break
        log(f"re-checking {len(extra)} possible short piece(s)")
        cands = sorted(set(cands) | set(extra))
    prog(0.88)

    # ---- clean up: [a, b, d or None] in stretched samples
    R = [[a, b, (cands[s] if s != UNM else None)] for a, b, s in runs]
    for x in R:
        if x[2] is not None and x[1] - x[0] < 0.5 * F:      # tiny blips -> unmatched
            x[2] = None

    def merge(rows):
        out = []
        for x in rows:
            if out and ((out[-1][2] is None and x[2] is None) or
                        (out[-1][2] is not None and x[2] is not None and abs(out[-1][2] - x[2]) <= 1)):
                if x[2] is not None and x[1] - x[0] > out[-1][1] - out[-1][0]:
                    out[-1][2] = x[2]
                out[-1][1] = x[1]
            else:
                out.append(list(x))
        return out

    R = merge(R)
    for k in range(1, len(R) - 1):       # unplaced between equal offsets = blur / fade: keep the dub
        if R[k][2] is None and R[k - 1][2] is not None and R[k + 1][2] is not None \
                and abs(R[k - 1][2] - R[k + 1][2]) <= 1:
            R[k][2] = R[k - 1][2]
    R = merge(R)

    refined = []
    for a, b, d in R:
        check()
        if d is None:
            refined.append([a, b, None, 0.0])
        else:
            df, sc = refine_offset(T, O, a, b, recenter(T, O, a, b, d))
            refined.append([a, b, df, sc])
    merged: list = []
    for x in refined:                    # neighbours that now agree -> one piece
        if merged and x[2] is not None and merged[-1][2] is not None and abs(merged[-1][2] - x[2]) < 0.5:
            p = merged[-1]
            la, lb = p[1] - p[0], x[1] - x[0]
            p[2] = (p[2] * la + x[2] * lb) / (la + lb)
            p[3] = (p[3] * la + x[3] * lb) / (la + lb)
            p[1] = x[1]
        else:
            merged.append(x)

    dub_len = len(Traw) / F
    pieces = []
    for a, b, d, sc in merged:
        ta = 0.0 if a == 0 else (a - 0.5) / F / r
        tb = dub_len if b >= len(T.n) else (b - 0.5) / F / r
        pieces.append(Piece(ta, tb, None if d is None else d / F, float(sc)))
    prog(1.0)
    al = Alignment(r, pieces)
    matched = sum(p.dub_end - p.dub_start for p in al.segments)
    if matched < 0.2 * dub_len:
        raise MatchError("These two videos don't seem to be the same film: only "
                         f"{100 * matched / dub_len:.0f}% of the dubbed video was found in the original.")
    return al
