# Changelog

All notable changes are listed here. The newest version is on top. The heading of each version must look like
`## [1.0.0] - 2026-12-12`: the release workflow copies that section into the GitHub Release notes.

## [1.0.0] - 2026-12-12

First public release.

### Added
- Windows app: drop the original video on the left and the dubbed video on the right, choose where to save,
  press **Start**. One animated progress bar with the current step and the time left; no settings and nothing
  is stored on disk.
- Picture-based matching of the dub to the original (works across languages), with detection of PAL ↔ film
  speed differences (25 / 24 / 23.976 fps) and correction of the dub audio's speed and pitch.
- Gaps in the dub (trimmed intro, censored scenes, missing credits) are filled with the original audio. Material that
  exists only in the dub, such as a censor-board card, is dropped; the picture is always the original's.
- Sub-sample alignment and snapping to the exact picture cuts for accurate lip-sync; 40 ms cross-fades where dub
  and original audio meet; the volume of the original-audio gaps is matched to the dub.
- The video stream is copied untouched. Subtitles, chapters and attachments of the original are kept.
- Safe by design: inputs are never modified, output is written to a temporary file and moved into place when
  complete, cancelling or failing removes everything created, free disk space is checked first.
- Low memory use (built for 8 GB PCs); both videos are read in parallel, with GPU decoding where available.
- `--self-test` builds a test film and runs a whole job to prove an installation works; command-line interface
  for scripting (`python -m opendubbing --cli`).
- Windows exe (single file) and portable zip, built by GitHub Actions with a bundled LGPL FFmpeg.
