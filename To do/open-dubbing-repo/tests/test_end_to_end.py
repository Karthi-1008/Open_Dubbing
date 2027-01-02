"""Full runs on generated films: encode -> process -> check every second of the result's audio."""
import os
import shutil
import subprocess
import threading

import numpy as np
import pytest

from open_dubbing.engine import (Cancelled, CancelToken, OpenDubbingError, JobOptions, MediaError, run_job)
from open_dubbing.selftest import PAL, check_output, make_media

pytestmark = pytest.mark.slow


@pytest.fixture(scope="module")
def media_cut(tools, tmp_path_factory):
    return make_media(tools, str(tmp_path_factory.mktemp("cut")), duration=180, section=20)


@pytest.fixture(scope="module")
def media_pal(tools, tmp_path_factory):
    return make_media(tools, str(tmp_path_factory.mktemp("pal")), duration=180, section=20, speed=PAL,
                      letterbox=True)


def _assert_good(tools, media, res):
    total, wrong, lags = check_output(tools, media, res.output_path)
    p95 = float(np.percentile(np.abs(lags), 95))
    assert total > 50
    assert wrong == 0, f"{wrong} of {total} windows have the wrong audio"
    assert p95 < 90, f"lip-sync error p95 {p95:.0f} ms"


def test_cut_dub(tools, media_cut, tmp_path):
    updates = []
    res = run_job(JobOptions(media_cut.original, media_cut.dub, str(tmp_path), hwaccel=False),
                  on_progress=updates.append, tools=tools)
    assert res.ratio == 1.0
    assert os.path.basename(res.output_path) == "original - Tamil.mkv"
    _assert_good(tools, media_cut, res)
    fr = [u.fraction for u in updates]
    assert fr == sorted(fr) and fr[-1] == pytest.approx(1.0)
    assert not [n for n in os.listdir(tmp_path) if n.startswith(".open-dubbing-tmp")]   # temp folder removed


def test_pal_letterboxed_dub(tools, media_pal, tmp_path):
    res = run_job(JobOptions(media_pal.original, media_pal.dub, str(tmp_path)), tools=tools)
    assert res.ratio == pytest.approx(PAL, abs=1e-3)
    _assert_good(tools, media_pal, res)


def test_output_keeps_video_untouched_and_tags_language(tools, media_cut, tmp_path):
    res = run_job(JobOptions(media_cut.original, media_cut.dub, str(tmp_path), keep_original_audio=True,
                             hwaccel=False), tools=tools)
    out = subprocess.run([tools.ffprobe, "-v", "error", "-show_entries",
                          "stream=codec_type,codec_name:stream_tags=language", "-of", "csv=p=0", res.output_path],
                         capture_output=True, text=True).stdout.split()
    assert out[0].startswith("mpeg4,video")
    assert any("tam" in s for s in out if "audio" in s)
    assert sum("audio" in s for s in out) == 2


def test_second_run_does_not_overwrite(tools, media_cut, tmp_path):
    a = run_job(JobOptions(media_cut.original, media_cut.dub, str(tmp_path), hwaccel=False), tools=tools)
    b = run_job(JobOptions(media_cut.original, media_cut.dub, str(tmp_path), hwaccel=False), tools=tools)
    assert a.output_path != b.output_path and os.path.exists(a.output_path)


def test_cancel_leaves_nothing_behind(tools, media_cut, tmp_path):
    tok = CancelToken()
    seen = []

    def on_progress(u):
        seen.append(u)
        if u.fraction > 0.3:
            tok.cancel()

    with pytest.raises(Cancelled):
        run_job(JobOptions(media_cut.original, media_cut.dub, str(tmp_path), hwaccel=False),
                on_progress=on_progress, token=tok, tools=tools)
    assert os.listdir(tmp_path) == []


def test_cancel_from_another_thread_is_quick(tools, media_cut, tmp_path):
    tok = CancelToken()
    threading.Timer(1.0, tok.cancel).start()
    with pytest.raises(Cancelled):
        run_job(JobOptions(media_cut.original, media_cut.dub, str(tmp_path), hwaccel=False), token=tok,
                tools=tools)
    assert os.listdir(tmp_path) == []


def test_friendly_errors(tools, media_cut, tmp_path):
    with pytest.raises(OpenDubbingError, match="two different videos"):
        run_job(JobOptions(media_cut.original, media_cut.original, str(tmp_path)), tools=tools)
    with pytest.raises(OpenDubbingError, match="doesn't exist"):
        run_job(JobOptions(media_cut.original, media_cut.dub, str(tmp_path / "nope")), tools=tools)
    silent = str(tmp_path / "silent.mkv")
    subprocess.run([tools.ffmpeg, "-v", "error", "-i", media_cut.dub, "-an", "-c", "copy", silent], check=True)
    with pytest.raises(MediaError, match="no audio"):
        run_job(JobOptions(silent, media_cut.dub, str(tmp_path)), tools=tools)
    junk = tmp_path / "junk.mp4"
    junk.write_bytes(b"not a video" * 100)
    with pytest.raises(MediaError):
        run_job(JobOptions(media_cut.original, str(junk), str(tmp_path)), tools=tools)


def test_cli(tools, media_cut, tmp_path):
    from open_dubbing.cli import main
    assert main([media_cut.original, media_cut.dub, "-o", str(tmp_path), "--name", "x.mkv", "--no-gpu"]) == 0
    assert (tmp_path / "x.mkv").exists()
    shutil.rmtree(tmp_path)
