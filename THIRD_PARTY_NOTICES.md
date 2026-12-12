# Third-party notices

Open Dubbing is MIT-licensed (see `LICENSE`). The Windows release bundles the following components.
Each keeps its own licence.

| Component | Used for | Licence | Source |
|---|---|---|---|
| **FFmpeg** (LGPL build, shared libraries) | reading, decoding and writing video/audio | GNU LGPL v2.1 or later | https://ffmpeg.org/download.html#get-sources — build scripts: https://github.com/BtbN/FFmpeg-Builds |
| **Qt for Python (PySide6) / Qt 6** | the window | GNU LGPL v3 | https://code.qt.io/ · https://pypi.org/project/PySide6-Essentials/ |
| **NumPy** | the picture-matching maths | BSD 3-Clause | https://numpy.org |
| **Python** | runtime | PSF License | https://www.python.org |
| **PyInstaller** (bootloader) | turning the app into an exe | GPL v2 with the bootloader exception (the exe is not GPL) | https://pyinstaller.org |
| **Inter** typeface | text in the window | SIL Open Font License 1.1 | https://rsms.me/inter/ (licence: `src/open_dubbing/gui/assets/fonts/OFL.txt`) |

## LGPL components (FFmpeg and Qt)

FFmpeg and Qt are used as separate, dynamically linked libraries. They are not modified.
You may replace them with your own builds:

* **Portable zip** (`OpenDubbing-<version>-win64-portable.zip`): the libraries are plain `.dll` files inside
  the folder. FFmpeg is in `_internal\ffmpeg\`, Qt in `_internal\PySide6\`. Replace them and run `OpenDubbing.exe`.
* **Single-file exe**: it unpacks the same files to a temporary folder when started. To use modified
  libraries, use the portable zip, or rebuild from this repository (`build.bat`); set `FFMPEG_URL`
  to use a different FFmpeg build.

The FFmpeg build used for a release is recorded in `_internal\ffmpeg\FFMPEG_SOURCE.txt` inside the portable
zip (exact file name, download address and SHA-256), together with the FFmpeg licence text.
No GPL-only encoders (such as x264) are included; Open Dubbing never re-encodes the picture.
