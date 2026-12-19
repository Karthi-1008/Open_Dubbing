<div align="center">

<img src="docs/assets/banner.svg" alt="Open Dubbing: fill the gaps of a dubbed video with the original audio" width="100%">

<br>

[![Download for Windows](https://img.shields.io/badge/Download_for_Windows-8B5CF6?style=for-the-badge&logo=windows11&logoColor=white)](https://github.com/Karthi-1008/Open_Dubbing/releases/latest)
&nbsp;
[![Latest release](https://img.shields.io/github/v/release/Karthi-1008/Open_Dubbing?style=for-the-badge&color=22D3EE&label=release)](https://github.com/Karthi-1008/Open_Dubbing/releases/latest)
&nbsp;
[![Downloads](https://img.shields.io/github/downloads/Karthi-1008/Open_Dubbing/total?style=for-the-badge&color=F472B6&label=downloads)](https://github.com/Karthi-1008/Open_Dubbing/releases)

[![CI](https://img.shields.io/github/actions/workflow/status/Karthi-1008/Open_Dubbing/ci.yml?style=flat-square&label=CI)](https://github.com/Karthi-1008/Open_Dubbing/actions/workflows/ci.yml)
![Windows 10 | 11](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4?style=flat-square&logo=windows11&logoColor=white)
![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white)
![PySide6](https://img.shields.io/badge/UI-PySide6%20%2F%20Qt-41CD52?style=flat-square&logo=qt&logoColor=white)
![FFmpeg LGPL](https://img.shields.io/badge/FFmpeg-LGPL-007808?style=flat-square&logo=ffmpeg&logoColor=white)
[![MIT](https://img.shields.io/badge/license-MIT-F472B6?style=flat-square)](LICENSE)

**[Get it](#-get-it) · [How it works](#-how-it-works) · [Verify](#-check-the-result) · [Features](#-features) · [FAQ](#-faq) · [Build it yourself](#-build-it-yourself) · [Website](https://karthi-1008.github.io/Open_Dubbing/)**

</div>

<br>

## ✨ In one sentence

Give Open Dubbing a **complete, uncut film** and a **dubbed copy that has parts missing**: a trimmed intro, censored
scenes, no end credits, everything shifted by a minute or two. It returns **the full film with the dub's audio**, and
every part the dub doesn't have keeps the **original audio, exactly as it was**.

> [!NOTE]
> No settings, no timeline, no subtitles, no files left behind. Two boxes, one folder, one button, one progress bar.

<br>

<div align="center">
<img src="docs/assets/app-preview.svg" alt="The Open Dubbing window while a job runs" width="92%">
<br>
<sub>Illustration of the app window while a job runs.</sub>
</div>

<br>

## 🚀 Get it

| | |
|---|---|
| **1. Download** | Open the [**latest release**](https://github.com/Karthi-1008/Open_Dubbing/releases/latest) and download `OpenDubbing-<version>-win64.exe`. |
| **2. Double-click** | No installer, nothing to set up. FFmpeg is already inside. |
| **3. Drop two videos** | **Original** on the left, **dubbed** on the right (or click a box to browse). Dropping both onto the window at once works too. |
| **4. Press Start** | Watch the bar. When it turns green, press **Show in folder**. |

The result is saved as `<original name> - Tamil.mkv`. Then press **Verify** to check it. The language word comes from the dub's audio tag; with no tag it
says `Dubbed`.

> [!TIP]
> Prefer a folder over a single file? Download the `-portable.zip`. It is the same app, unzipped, and starts a little faster.

> [!IMPORTANT]
> **Windows SmartScreen** may say *"Windows protected your PC"* because the app is not code-signed.
> Click **More info → Run anyway**. Every download has a checksum in `SHA256SUMS.txt` on the release page, and you can
> [build the exe yourself](#-build-it-yourself).

**Needs:** Windows 10 or 11 (64-bit) and free disk space in the export folder: about the size of the original video
plus roughly 3 GB of temporary audio for a two-hour film (checked before it starts). It is built for an **8 GB RAM** PC.

<br>

## 🧠 How it works

The two videos speak different languages, so Open Dubbing never compares the sound. It compares **what you see**.

```mermaid
flowchart LR
    A(["🎞️ Original<br/>full and uncut"]) --> M
    B(["🗣️ Dubbed<br/>trimmed or censored"]) --> M
    M{{"🔎 Match by picture<br/>speed · cuts · offsets"}} --> F["🧩 Fill the gaps<br/>with original audio"]
    F --> O(["✅ Original picture<br/>with the dub's audio"])
    classDef orig fill:#0E4A5A,stroke:#22D3EE,color:#ffffff
    classDef dub fill:#4C2F9E,stroke:#8B5CF6,color:#ffffff
    classDef mid fill:#1B2236,stroke:#5C6A9A,color:#ffffff
    classDef out fill:#065F46,stroke:#34D399,color:#ffffff
    class A orig
    class B dub
    class M,F mid
    class O out
```

<div align="center">
<img src="docs/assets/timeline.svg" alt="Original, dub and result timelines: gaps in the dub are filled with the original audio" width="100%">
</div>

1. **Fingerprint.** Both videos are read once into tiny grey pictures, ten per second, using only the middle of the
   frame (corner logos and burned-in subtitles are ignored). Black bars are removed first.
2. **Speed.** A dub made from a 25 fps (PAL) master of a 23.976 fps film plays about 4 % faster. Open Dubbing detects this
   and stretches the dub audio back, pitch included.
3. **Match.** Every piece of the dub is placed on the original. A small dynamic-programming pass decides, second by
   second, where each dub moment belongs, including *"not in the original"* for material that only exists in the dub,
   such as a censor card.
4. **Exact cuts.** Each boundary is snapped to the real picture cut, which is what keeps lip-sync right.
5. **Mix and save.** Dub audio goes where the dub has it, original audio everywhere else, with a 40 ms cross-fade at the
   joins and matched loudness. The **picture is copied, not re-encoded**.

Details, constants and the tests behind them: [`docs/HOW_IT_WORKS.md`](docs/HOW_IT_WORKS.md).

<br>

## ✅ Check the result

After a job, press **Verify** (or `Ctrl` + `Shift` + `V`). Open Dubbing reads the finished video and shows a report with a score, a strip of the whole film (violet = dub audio, cyan = original audio, ticks = places to look at) and one row per check. Nothing is saved or changed. **Check a video…** in the footer does the same for any video file; if an original is in the left box it is used as the reference.

| Check | What it looks at |
|---|---|
| **File** | video and audio tracks, language tag, length |
| **Picture** | decodes the picture and counts errors (key frames; every frame with `--deep`) |
| **Audio** | digital-silence dropouts, clipping |
| **Picture and sound together** | do they end together, do the tracks start together |
| **Scene matching** | how confident the picture matching was for every dub piece (after a job) |
| **Lip sync (estimate)** | compares the timing of music and effects in the dubbed parts with the original's, every minute, within ±1.5 s |

> [!IMPORTANT]
> The sync figure is an **estimate from sound patterns, not from the lips**. Dialogue-only scenes may be "not measured"; the report says so instead of guessing.

From the command line:

```bash
python -m open_dubbing --cli verify RESULT.mkv --original ORIGINAL.mkv   # add --deep to decode every frame
```

<br>

## 🎯 Features

<table>
<tr>
<td width="33%" valign="top">

### 🖱️ Simple by design
Two drop boxes, an export folder, **Start**. A three-step indicator shows where you are. Nothing else to learn.

</td>
<td width="33%" valign="top">

### 🎞️ Matches by picture
Works across languages and across different audio. Handles **PAL ↔ film speed** differences (25 / 24 / 23.976 fps).

</td>
<td width="33%" valign="top">

### 🧩 Gaps filled for you
Trimmed intro, censored scenes, missing credits: all filled with the **original audio, untouched**.

</td>
</tr>
<tr>
<td valign="top">

### 🎯 Lip-sync accurate
Sub-sample alignment and snapping to the exact picture cuts. On generated test films the median error is about **11 ms**.

</td>
<td valign="top">

### 💾 Quality kept
The video stream is **copied**, never re-encoded. Subtitles, chapters and extra tracks of the original stay.

</td>
<td valign="top">

### 🪶 Light on the PC
Built for **8 GB RAM**: audio lives on disk and is read in small blocks. Both videos are read in parallel, with GPU decoding when available.

</td>
</tr>
<tr>
<td valign="top">

### 🔒 Private
Works fully **offline**. Your videos never leave the PC. Nothing is stored: no settings, no logs, no JSON.

</td>
<td valign="top">

### 🛡️ Safe
Inputs are never modified. Output is written to a temporary file first. Cancel or fail and everything it made is removed.

</td>
<td valign="top">

### ⌨️ Comfortable
Drop anywhere, swap button, shortcuts, a confetti burst at the finish, **Show in folder · Play · Verify · Copy · New** buttons, the percentage in the window title, and the PC stays awake while it works.

</td>
</tr>
</table>

### ⌨️ Shortcuts

| Do this | Keys or gesture |
|---|---|
| Add the next missing video | `Ctrl` + `O` |
| Start | `Ctrl` + `Enter` |
| Stop the running job (asks first) | `Esc` |
| Choose a file in a focused box | `Enter` or `Space` |
| Remove the file from a focused box | `Delete` |
| Verify the result, or check any video | `Ctrl` + `Shift` + `V` |
| Swap original and dub | click the round button between the boxes |
| Add both at once | drop two files on the window: the larger one becomes the original |

<br>

## ❓ FAQ

<details>
<summary><b>It stopped with "These two videos don't seem to be the same film…"</b></summary>

<br>

The picture of the dub could not be found in the original. Check you picked the right pair. A different edit of the
film, or a copy that is zoomed or re-framed, may not match. Open Dubbing stops with a message instead of guessing.

</details>

<details>
<summary><b>How long does it take?</b></summary>

<br>

Most of the time goes into reading both videos once, so it depends on their length and your PC (a GPU helps). The bar
shows the step and the time left after the first few percent.

</details>

<details>
<summary><b>Which language does it work with?</b></summary>

<br>

Any. "Tamil" in the examples is only a label taken from the dub's audio tag. The original can be in any language too.

</details>

<details>
<summary><b>What file do I get? Will it play everywhere?</b></summary>

<br>

An <b>MKV</b> with the original picture, the dub's audio (AAC, 192 kbit/s stereo or 384 kbit/s for 5.1) and the
original's subtitles and chapters. Most players open MKV (VLC, MPC-HC, Kodi, Plex and many TVs). If yours doesn't, VLC
does.

</details>

<details>
<summary><b>The dub has a censor-board card at the start. Is it in the result?</b></summary>

<br>

No. Anything that exists only in the dub is dropped, because the picture always comes from the original. The part of the
film it replaced simply keeps its original audio.

</details>

<details>
<summary><b>Does it upload my videos or need internet?</b></summary>

<br>

No. Open Dubbing has no network code and works offline.

</details>

<details>
<summary><b>My dub file has several language tracks. Can all be filled?</b></summary>

<br>

Not yet. Only the **first audio track** of the dub is used. Run it once per language, with one dub file each.

</details>

<details>
<summary><b>Can I keep the original audio as a second track?</b></summary>

<br>

Yes, with the command-line version: <code>python -m open_dubbing --cli ORIGINAL DUB -o OUT --keep-original-audio</code>.
The window always writes the dub audio only.

</details>

<details>
<summary><b>Windows says the app is unsafe.</b></summary>

<br>

It is not code-signed (certificates cost money), so SmartScreen warns about any new unsigned program. Choose
<b>More info → Run anyway</b>, compare the checksum with <code>SHA256SUMS.txt</code>, or build it yourself.

</details>

<br>

## 🛠️ Build it yourself

You don't have to: GitHub Actions builds the exe ([`release.yml`](.github/workflows/release.yml)) whenever a version tag
such as `v1.0.0` is pushed, and attaches it to the Release.

<details>
<summary><b>On Windows (one command)</b></summary>

<br>

Needs 64-bit Python 3.10+ and internet.

```bat
build.bat
```

It creates a private virtual environment, downloads an **LGPL** FFmpeg build and verifies its checksum, runs the tests,
builds `OpenDubbing.exe` and a portable folder with PyInstaller, **self-tests the built app**, and writes everything to
`dist\release\`. Options: `build.bat -Full` also runs the slow end-to-end tests; `-SkipTests`, `-SkipSelfTest`.

</details>

<details>
<summary><b>From source (any OS, ffmpeg on PATH)</b></summary>

<br>

```bash
pip install -r requirements.txt
python -m open_dubbing                                    # the app
python -m open_dubbing --cli ORIGINAL.mkv DUB.mp4 -o OUT  # same engine, command line (--help for options)
python -m open_dubbing --self-test                        # builds a test film, runs a whole job, checks the result
```

Tests: `pip install -r requirements-dev.txt`, then `python -m pytest -q` (`-m "not slow"` skips the end-to-end runs).

</details>

<details>
<summary><b>For an automated agent</b></summary>

<br>

Step-by-step publishing guide: [`AGENT_INSTRUCTIONS.md`](AGENT_INSTRUCTIONS.md).

</details>

<details>
<summary><b>Project layout</b></summary>

<br>

```text
src/open_dubbing/engine/    matching and audio engine (no UI): features, align, audio, pipeline, verify
src/open_dubbing/gui/       the window: custom-painted widgets, report window, confetti, worker threads, theme
src/open_dubbing/cli.py     command line            src/open_dubbing/selftest.py   generated-film self-test
tests/                 unit, end-to-end and window tests
packaging/             PyInstaller spec, version info, icon
scripts/               Windows build helpers (FFmpeg download, build, icon)
docs/                  technical notes and the illustrations used in this README
site/                  the GitHub Pages website (plain HTML, CSS and JavaScript)
.github/workflows/     CI and the release builder
```

</details>

<br>

## 💡 Ideas (not promises)

- [ ] Several dub languages in one run, with a track picker
- [ ] **Remix mode** (separate menu): keep the original's full-quality soundtrack (its music, effects and surround
      channels) and swap in only the dub's dialogue, instead of replacing the whole mix
- [ ] A real lip-movement check (the current sync figure is an estimate from sound)
- [ ] Code-signed builds, so SmartScreen stays quiet
- [ ] A queue for several films at once
- [ ] Choosing the audio codec in the window
- [ ] Light theme

Have one of your own? [Open an issue](https://github.com/Karthi-1008/Open_Dubbing/issues/new/choose).

<br>

## 🤝 Contributing and licences

Bug reports and pull requests are welcome: see [`CONTRIBUTING.md`](CONTRIBUTING.md). Open Dubbing is
[MIT](LICENSE)-licensed. The Windows release bundles **FFmpeg** (LGPL), **Qt for Python** (LGPL), **NumPy** (BSD) and
the **Inter** font (OFL); see [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

<div align="center">

<br>

<img src="docs/assets/logo.svg" width="56" alt="">

<sub>Please use Open Dubbing only with videos you have the right to use.</sub>

</div>
