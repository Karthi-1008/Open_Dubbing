<p align="center">
  <img src="docs/logo.png" width="96" alt="Open Dubbing logo">
</p>

<h1 align="center">Open Dubbing</h1>

<p align="center">
  <b>Put a dub's audio onto the full, uncut original video, and fill every missing part with the original audio.</b><br>
  A simple Windows app: drop two videos, press Start.
</p>

<p align="center">
  <a href="https://github.com/Karthi-1008/Open_Dubbing/releases/latest"><b>⬇ Download for Windows</b></a> ·
  <a href="https://github.com/Karthi-1008/Open_Dubbing/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/Karthi-1008/Open_Dubbing/actions/workflows/ci.yml/badge.svg"></a> ·
  <a href="LICENSE">MIT licence</a>
</p>

<p align="center">
  <img src="docs/screenshot-running.png" width="760" alt="Open Dubbing while it works">
</p>

## What it does

A dubbed copy of a film is often *shorter* than the original. The intro is trimmed, scenes are censored,
the end credits are missing, and everything is shifted by a minute or two. Open Dubbing takes

1. the **original video**: complete and uncut, with its own audio, in any language, and
2. the **dubbed video**: any video that carries the dubbed audio (cut, censored or trimmed),

and writes **the original video with the dub's audio** placed exactly where it belongs. Every part the dub
doesn't have (intro, censored scenes, credits) keeps the **original audio, untouched**. The picture always
comes from the original, so a censor-board card or a logo that only exists in the dub never reaches the result.

* **Nothing to set up.** Two drop boxes, an export folder, a Start button and a progress bar. No settings, no
  subtitles, no timeline, no files left behind (no JSON, no logs, no config).
* **Matches by picture, not by sound.** The two videos have different languages, so Open Dubbing compares what you
  *see* and finds the exact frame where every piece of the dub belongs. That is why lip-sync stays right.
* **Handles speed differences.** A dub that was converted between 25 fps (PAL) and 23.976 / 24 fps plays about
  4 % faster or slower. Open Dubbing detects this and stretches the dub audio back, pitch included.
* **Quality kept.** The video is copied, not re-encoded. Subtitles, chapters and extra tracks of the original
  stay. Only the audio is written new (AAC, or AC-3 / FLAC with the command line).
* **Light on the PC.** Built for an 8 GB machine: audio is kept on disk and read in small blocks, and both
  videos are read in parallel (with GPU decoding when available).
* **Safe.** It never touches your input files, writes to a temporary file first, and removes everything it made
  if you cancel or something fails.

## Use it

1. Download **`OpenDubbing-<version>-win64.exe`** from the [latest release](https://github.com/Karthi-1008/Open_Dubbing/releases/latest)
   and double-click it. (Prefer a folder? The `-portable.zip` is the same app unpacked; it starts a little faster.)
2. Drop the **original video** on the left and the **dubbed video** on the right (or click a box to browse).
3. Check the export folder at the bottom (it starts as the original's folder) and press **Start**.
4. Watch the bar. When it says **Done**, press *Show in folder*. The file is named
   `<original name> - Tamil.mkv` (the language comes from the dub's audio tag, or "Dubbed" if it has none).

<p align="center"><img src="docs/screenshot-ready.png" width="640" alt="Both videos added, ready to start"></p>

Requirements: Windows 10 or 11, 64-bit. Free disk space of about the size of the original video plus 3 GB while
it works (Open Dubbing checks this before starting). You can minimise the window; the PC stays awake until it finishes.

> **Windows SmartScreen:** the app is not code-signed, so Windows may say *"Windows protected your PC"*.
> Click **More info → Run anyway**. Checksums for every download are in `SHA256SUMS.txt` on the release page,
> and you can build the exe yourself (below) to be sure.

### If it stops with a message

| Message | What it means |
|---|---|
| *These two videos don't seem to be the same film…* | The picture of the dub could not be found in the original. Check you picked the right pair. |
| *…has no audio track* | One of the files has only picture, no sound. |
| *Not enough free space in the export folder* | Choose another export folder or free some disk space. |
| *…could not be opened as a video* | The file is damaged, unfinished (still downloading) or not a video. |

Click **Show Details** in the message box for the technical text; include it if you report a bug.

## Limits (by design)

* The two files must be **the same film's picture**. A different edit or a completely re-framed (zoomed or cropped)
  copy may not match; Open Dubbing then stops with a message instead of guessing.
* It only mixes **audio**. It does not translate, change subtitles or re-time the picture.
* Sound that exists only in the dub (for example a Tamil-only censor card) is dropped, because the original
  picture has nothing at that point.
* The handled speed ratios are 1 : 1, PAL ↔ film (25 ↔ 23.976) and 25 ↔ 24.

## How it works (short)

Both videos are decoded once into tiny grey pictures, ten per second, using only the middle of the frame
(so corner logos and burned-in subtitles don't matter). The dub's picture sequence is then slid along the
original's to find where each piece fits; a small dynamic-programming pass decides, second by second, which
original position each dub moment belongs to, including "not in the original" for dub-only material.
Every cut is then snapped to the exact hard picture cut, and the audio is assembled and muxed with the original
video. Details and the tuning constants are in [`docs/HOW_IT_WORKS.md`](docs/HOW_IT_WORKS.md).

## Build it yourself

You don't have to: the Windows exe is built by GitHub Actions
([`release.yml`](.github/workflows/release.yml)) every time a version tag is pushed.

**On Windows** (needs 64-bit Python 3.10+ and internet):

```bat
build.bat
```

It makes a private virtual environment, downloads an LGPL build of FFmpeg and checks its checksum, runs the tests,
builds `OpenDubbing.exe` and a portable folder with PyInstaller, runs the built app's self-test, and writes everything
to `dist\release\` (exe, portable zip, `SHA256SUMS.txt`, release notes). Options: `build.bat -Full` also runs
the slow end-to-end tests; `-SkipTests`, `-SkipSelfTest`.

**Run from source** (any OS with ffmpeg on `PATH`, or in `vendor/ffmpeg`):

```bash
pip install -r requirements.txt
python -m opendubbing                                    # the app
python -m opendubbing --cli ORIGINAL.mkv DUB.mp4 -o OUT  # same engine, command line (see --help)
python -m opendubbing --self-test                        # builds a test film, runs a whole job, checks the result
```

**Tests:** `pip install -r requirements-dev.txt`, then `python -m pytest -q`
(`-m "not slow"` skips the end-to-end runs that encode small test films).

A step-by-step guide for an automated agent is in [`AGENT_INSTRUCTIONS.md`](AGENT_INSTRUCTIONS.md).

## Project layout

```
src/opendubbing/engine/   the matching and audio engine (no UI): features, align, audio, pipeline
src/opendubbing/gui/      the window: custom-painted widgets, worker threads
src/opendubbing/cli.py    command line     src/opendubbing/selftest.py   generated-film self-test
tests/                unit, end-to-end and window tests
packaging/            PyInstaller spec, version info, icon      scripts/   Windows build helpers
.github/workflows/    CI and the release builder
```

## Contributing & licences

Bug reports and pull requests are welcome; see [`CONTRIBUTING.md`](CONTRIBUTING.md). Open Dubbing is
[MIT](LICENSE)-licensed. The Windows release bundles FFmpeg (LGPL), Qt for Python (LGPL), NumPy, and the Inter
font; see [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

Please use Open Dubbing only with videos you have the right to use.
