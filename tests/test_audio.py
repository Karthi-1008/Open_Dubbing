import numpy as np
import pytest

from open_dubbing.engine import CancelToken
from open_dubbing.engine.align import Alignment, Piece
from open_dubbing.engine.audio import SR, level_gain, plan_output, render


def _render(O, T, segs, gain=1.0, fade_ms=40):
    chunks = []
    seen = []
    render(O, T, segs, chunks.append, gain, fade_ms, CancelToken(), seen.append)
    out = np.frombuffer(b"".join(chunks), "<i2").reshape(-1, O.shape[1])
    assert seen[-1] == pytest.approx(1.0)
    return out


def test_plan_output_maps_pieces_onto_the_original_timeline():
    al = Alignment(1.0, [Piece(0, 3, None), Piece(3, 13, 7.0), Piece(13, 20, 12.0)])
    segs = plan_output(al, n_orig=60 * SR, n_dub=20 * SR)
    assert segs == [[10 * SR, 20 * SR, 3 * SR], [25 * SR, 32 * SR, 13 * SR]]


def test_plan_output_clips_to_both_files_and_resolves_overlaps():
    al = Alignment(1.0, [Piece(0, 10, -2.0),          # starts before the original does
                         Piece(10, 20, -1.0),         # overlaps the end of the first piece
                         Piece(20, 30, 25.0)])        # runs past the end of the original
    segs = plan_output(al, n_orig=50 * SR, n_dub=30 * SR)
    assert segs[0] == [0, 8 * SR, 2 * SR]
    assert segs[1] == [9 * SR, 19 * SR, 10 * SR]
    assert segs[2] == [45 * SR, 50 * SR, 20 * SR]


def test_plan_output_with_speed_ratio():
    r = 25 / 24
    al = Alignment(r, [Piece(0, 24, 1.0)])
    (A, B, S), = plan_output(al, n_orig=40 * SR, n_dub=int(26 * SR))
    assert (A, S) == (SR, 0)
    assert B == int(round((r * 24 + 1) * SR))


def test_render_uses_dub_inside_segments_and_original_elsewhere():
    n = 50 * SR
    O = np.full((n, 2), 1000, np.int16)
    T = np.full((30 * SR, 2), -2000, np.int16)
    segs = [[10 * SR, 20 * SR, 0]]
    out = _render(O, T, segs, gain=1.5)
    assert len(out) == n
    assert (out[: 10 * SR - 1] == 1500).all()                 # gap: original audio with gain
    assert (out[10 * SR + 2000: 20 * SR - 2000] == -2000).all()  # dub
    assert (out[20 * SR + 1:] == 1500).all()
    fade = out[10 * SR: 10 * SR + int(0.04 * SR), 0]
    assert np.all(np.diff(fade.astype(np.int32)) <= 0)        # smooth crossfade, no click


def test_render_back_to_back_segments_have_no_fade_between_them():
    O = np.zeros((30 * SR, 1), np.int16)
    T = np.full((30 * SR, 1), 500, np.int16)
    out = _render(O, T, [[5 * SR, 10 * SR, 0], [10 * SR, 15 * SR, 20 * SR]])
    assert (out[5 * SR + 2000: 15 * SR - 2000] == 500).all()


def test_render_clips_instead_of_wrapping():
    O = np.full((SR * 2, 1), 30000, np.int16)
    T = np.zeros((SR, 1), np.int16)
    out = _render(O, T, [], gain=4.0)
    assert out.max() == 32767


def test_level_gain():
    O = (np.sin(np.arange(60 * SR) / 30) * 1000).astype(np.int16)[:, None]
    T = (np.sin(np.arange(60 * SR) / 30) * 2000).astype(np.int16)[:, None]
    segs = [[0, 40 * SR, 0]]
    assert level_gain(O, T, segs) == pytest.approx(2.0, rel=0.02)
    assert level_gain(O, T * 0 + 30000, segs) == 4.0           # clamped
    assert level_gain(O, T, [[0, SR, 0]]) == 1.0               # too little to measure
