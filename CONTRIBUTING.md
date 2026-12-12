# Contributing

Thanks for helping. Open Dubbing is small on purpose: two videos in, one video out, a progress bar. Changes that keep
that simplicity are the easiest to accept.

## Set up

```bash
python -m venv .venv && . .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
```

You also need `ffmpeg` and `ffprobe` on `PATH` (or in `vendor/ffmpeg/`; on Windows run `scripts/get_ffmpeg.ps1`).

## Check your change

```bash
python -m pyflakes src tests scripts packaging
python -m pytest -q                  # everything, about two minutes
python -m pytest -q -m "not slow"    # quick run, no video encoding
python -m open_dubbing --self-test        # whole job on a generated film
```

CI runs the same on Ubuntu and builds + self-tests the exe on Windows.

## Where things are

* `src/open_dubbing/engine/align.py` is pure NumPy (no ffmpeg, no Qt), so matching changes can be tested fast with the
  synthetic footage in `tests/synth.py`. Read `docs/HOW_IT_WORKS.md` before changing constants.
* The window is custom-painted (`gui/widgets.py`); render it headless with `QT_QPA_PLATFORM=offscreen`.
* Anything user-visible goes in `CHANGELOG.md`.

## Guidelines

* The app stays stateless: no settings files, logs or network access.
* Keep FFmpeg on the **LGPL** build.
* Error messages are for non-technical people: say what happened and what to do, and put the technical text in
  `details`.
