import os

import pytest

from open_dubbing.engine.media import MediaInfo, human_size
from open_dubbing.engine.pipeline import default_output_name, unique_path
from open_dubbing.engine.progress import STAGES, Progress


def _info(path, lang=""):
    return MediaInfo(path=path, vidx=0, aidx=1, width=1920, height=1080, fps=23.976, duration=7102.0, start=0.0,
                     channels=2, n_audio=1, audio_lang=lang, size=4_500_000_000)


def test_default_output_name_uses_language():
    assert default_output_name(_info("/m/Film.mkv"), _info("/d/x.mp4", "tam")) == "Film - Tamil.mkv"
    assert default_output_name(_info("/m/Film.mp4"), _info("/d/x.mp4", "")) == "Film - Dubbed.mkv"


def test_unique_path_never_overwrites(tmp_path):
    p1 = unique_path(str(tmp_path), "a.mkv")
    open(p1, "w").close()
    p2 = unique_path(str(tmp_path), "a.mkv")
    assert os.path.basename(p2) == "a 2.mkv"


def test_describe_and_sizes():
    d = _info("/m/Film.mkv").describe()
    assert "1:58:22" in d and "1920×1080" in d and "GB" in d
    assert human_size(1536) == "2 KB"
    assert human_size(1.5 * 1024 ** 3) == "1.5 GB"


def test_progress_is_monotonic_and_counts_steps():
    seen = []
    p = Progress(seen.append, min_interval=0)
    for key, _, _ in STAGES:
        p.begin(key)
        for f in (0.0, 0.5, 0.3, 1.0):          # a stage may report a smaller value; the bar must not go back
            p.update(f)
    p.finish()
    fr = [u.fraction for u in seen]
    assert fr == sorted(fr)
    assert fr[-1] == pytest.approx(1.0)
    assert seen[-1].step == len(STAGES) and seen[-1].steps == len(STAGES)
