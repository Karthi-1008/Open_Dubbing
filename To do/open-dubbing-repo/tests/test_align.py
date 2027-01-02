import math

import numpy as np
import pytest

from open_dubbing.engine import Cancelled, CancelToken, MatchError
from open_dubbing.engine.align import SR, align, quantize_ratio, viterbi, path_runs
from synth import F, dub_from, film, offset_at

PAL = 25 / (24000 / 1001)


def _check(al, truth, ratio, tol=0.15):
    assert al.ratio == pytest.approx(ratio, abs=2e-4)
    for d0, d1, off in truth:
        if d1 - d0 < 3:
            mids = [(d0 + d1) / 2]
        else:
            mids = np.linspace(d0 + 1, d1 - 1, 5)
        for m in mids:
            got = offset_at(al, m)
            assert got is not None, f"dub {m:.1f}s left unmatched"
            assert got == pytest.approx(off, abs=tol), f"dub {m:.1f}s placed {got - off:+.2f}s off"


def test_quantize_ratio_is_exact_for_asetrate():
    for r in (25 / 23.976, 23.976 / 25, 25 / 24, 24 / 25):
        q = quantize_ratio(r)
        assert abs(q - r) < 1e-4
        assert (SR / q) == pytest.approx(round(SR / q), abs=1e-6)
    assert quantize_ratio(1.0) == 1.0


def test_cut_and_censored_dub_same_speed():
    orig = film(600, seed=3)
    keep = [(30, 140), (146, 300), (302, 309), (316, 560)]      # missing intro, 6 s + 2 s + 7 s cuts, no credits
    dub, truth = dub_from(orig, keep, ratio=1.0, intro=4)
    al = align(orig, dub, F)
    _check(al, truth, 1.0)
    assert offset_at(al, 1.0) is None                          # dub-only intro card stays unmatched


def test_pal_speedup_is_detected_and_mapped():
    orig = film(600, seed=5)
    keep = [(12, 200), (210, 420), (425, 590)]
    dub, truth = dub_from(orig, keep, ratio=PAL, intro=3)
    al = align(orig, dub, F)
    _check(al, truth, quantize_ratio(PAL))


def test_large_offset_and_reordered_scene():
    orig = film(900, seed=8)
    keep = [(300, 420), (100, 160), (430, 800)]                 # a scene moved earlier in the dub
    dub, truth = dub_from(orig, keep)
    al = align(orig, dub, F)
    _check(al, truth, 1.0)


def test_unrelated_videos_raise_match_error():
    with pytest.raises(MatchError):
        align(film(300, seed=1), film(200, seed=2), F)


def test_too_short_raises_match_error():
    with pytest.raises(MatchError):
        align(film(300, seed=1), film(2, seed=1), F)


def test_cancel_stops_alignment():
    orig = film(300, seed=4)
    dub, _ = dub_from(orig, [(10, 250)])
    tok = CancelToken()
    tok.cancel()
    with pytest.raises(Cancelled):
        align(orig, dub, F, token=tok)


def test_viterbi_prefers_staying_unless_evidence_is_strong():
    # two candidate offsets; the evidence switches from 0 to 1 halfway
    E = np.zeros((200, 3), np.float32)
    E[:100, 0] = 1.0
    E[100:, 1] = 1.0
    E[:, 2] = 0.2          # "not in original"
    runs = path_runs(viterbi(E, 4.0, 12.0))
    assert [(a, b, s) for a, b, s in runs] == [(0, 100, 0), (100, 200, 1)]
    # a 2-sample blip is not worth a switch
    E2 = np.zeros((200, 3), np.float32)
    E2[:, 0] = 1.0
    E2[50:52, 0] = 0.0
    E2[50:52, 1] = 1.0
    assert len(path_runs(viterbi(E2, 4.0, 12.0))) == 1
    assert math.isfinite(float(E2.sum()))
