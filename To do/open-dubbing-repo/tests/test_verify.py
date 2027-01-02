"""The result check: pure-number parts run anywhere; the end-to-end part needs ffmpeg."""
import numpy as np
import pytest

from open_dubbing.engine import Check, Marker, VerifyReport
from open_dubbing.engine.verify import (ENV_RATE, FAIL, OK, SKIP, WARN, build_map, estimate_sync, fmt_time,
                                        rms_to_db, score_from, silence_runs, verify)


def _envelope(seconds=240, seed=1):
    rng = np.random.default_rng(seed)
    n = seconds * ENV_RATE
    noise = rng.normal(0, 10, n + 20)
    return (np.convolve(noise, np.ones(10) / 10, "same")[:n] - 40).astype(np.float32)


def test_rms_to_db_scale():
    db = rms_to_db(np.array([32768.0, 3276.8, 0.0]))
    assert db[0] == pytest.approx(0.0, abs=0.01)
    assert db[1] == pytest.approx(-20.0, abs=0.01)
    assert db[2] == -100.0


def test_silence_runs_finds_a_dropout_and_ignores_the_edges():
    env = np.full(60 * ENV_RATE, -40.0, np.float32)
    env[20 * ENV_RATE:23 * ENV_RATE] = -100.0          # a 3 s dropout in the middle
    env[:2 * ENV_RATE] = -100.0                         # silence at the very start is normal
    env[-2 * ENV_RATE:] = -100.0                        # and so is silence at the very end
    runs = silence_runs(env)
    assert len(runs) == 1
    assert runs[0] == pytest.approx((20.0, 23.0), abs=0.1)


def test_sync_estimate_measures_a_late_dub():
    ref = _envelope()
    out = np.roll(ref, 5)                               # the finished sound is 250 ms later than the original's
    wins = estimate_sync(out, ref)
    done = [w for w in wins if w.conclusive]
    assert len(done) >= 3
    assert all(w.shift_s == pytest.approx(0.25, abs=0.06) for w in done)
    assert not any(w.in_sync for w in done)


def test_sync_estimate_accepts_identical_sound():
    ref = _envelope(seed=2)
    wins = estimate_sync(ref.copy(), ref)
    done = [w for w in wins if w.conclusive]
    assert len(done) >= 3 and all(w.in_sync for w in done)


def test_sync_estimate_skips_flat_sound_and_respects_ranges():
    flat = np.full(240 * ENV_RATE, -50.0, np.float32)
    assert estimate_sync(flat, flat) == []
    ref = _envelope()
    assert estimate_sync(ref, ref, ranges=[(0.0, 5.0)]) == []          # no window mostly inside the range
    assert len(estimate_sync(ref, ref, ranges=[(0.0, 240.0)])) >= 3


def test_sync_estimate_short_input_gives_nothing():
    short = _envelope(seconds=10)
    assert estimate_sync(short, short) == []


def test_build_map_alternates_dub_and_original():
    m = build_map([(10.0, 20.0), (30.0, 40.0)], 50.0)
    assert m == [(0.0, 10.0, "original"), (10.0, 20.0, "dub"), (20.0, 30.0, "original"),
                 (30.0, 40.0, "dub"), (40.0, 50.0, "original")]
    assert build_map([], 30.0) == [(0.0, 30.0, "original")]
    assert build_map([(0.0, 30.0)], 30.0) == [(0.0, 30.0, "dub")]


def test_score_and_verdict_and_text():
    ok = Check("a", "File", OK, "fine")
    warn = Check("b", "Audio", WARN, "odd", ["detail"])
    bad = Check("c", "Picture", FAIL, "broken")
    skip = Check("d", "Lip sync (estimate)", SKIP, "n/a")
    assert score_from([ok, skip]) == 100
    assert score_from([ok, warn]) == 88
    assert score_from([bad, warn, warn]) == 36
    assert score_from([bad] * 5) == 0
    rep = VerifyReport("x.mkv", 90.0, [ok, warn], [Marker(61.0, "Sound seems 300 ms late", "warn")], [],
                       score_from([ok, warn]))
    assert rep.verdict == "warn" and rep.headline == "Worth a look"
    text = rep.to_text()
    assert "Worth a look (88/100)" in text and "[WARN] Audio: odd" in text and "1:01  Sound seems 300 ms late" in text
    assert "estimate" in text
    assert VerifyReport("x.mkv", 1.0, [ok], [], [], 100).verdict == "pass"
    assert VerifyReport("x.mkv", 1.0, [bad], [], [], 60).verdict == "fail"


def test_fmt_time():
    assert fmt_time(75) == "1:15" and fmt_time(3725) == "1:02:05" and fmt_time(-3) == "0:00"


# --------------------------------------------------------------------------- with ffmpeg
@pytest.mark.slow
def test_verify_a_real_result(tools, tmp_path):
    from open_dubbing.engine import JobOptions, run_job
    from open_dubbing.selftest import make_media
    media = make_media(tools, str(tmp_path / "src"), duration=120, section=20)
    res = run_job(JobOptions(media.original, media.dub, str(tmp_path), hwaccel=False), tools=tools)
    seen = []
    rep = verify(tools, res.output_path, reference=media.original, alignment=res.alignment,
                            on_progress=lambda x, label: seen.append(x))
    by = {c.key: c for c in rep.checks}
    assert {"file", "picture", "audio", "length", "match", "sync"} <= set(by)
    for key in ("file", "picture", "audio", "length"):
        assert by[key].status in (OK, WARN), (key, by[key])
    assert rep.map and rep.map[0][0] == pytest.approx(0.0, abs=0.05)
    assert seen and seen == sorted(seen) and seen[-1] == pytest.approx(1.0)
    assert rep.duration == pytest.approx(res.duration, abs=1.0)
    assert 0 <= rep.score <= 100


@pytest.mark.slow
def test_verify_rejects_a_file_that_is_not_a_video(tools, tmp_path):
    from open_dubbing.engine import MediaError
    junk = tmp_path / "notes.txt"
    junk.write_text("not a video")
    with pytest.raises(MediaError):
        verify(tools, str(junk))
