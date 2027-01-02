# How Open Dubbing works

Open Dubbing has one job: given the **original** film (complete, own audio) and a **dub** (picture + dubbed audio,
possibly trimmed or censored, possibly sped up or slowed down), produce the original picture carrying the dub's
audio, with the original audio wherever the dub has nothing.

The two files have different languages, so the **audio cannot be compared**. The **picture can**: a dub is made
from the same footage. Everything rests on one mapping,

```
original_time = ratio * dub_time + offset
```

where `ratio` is 1 (same speed) or a PAL/film factor, and `offset` is constant inside a *piece* of the dub and
jumps where something was cut. Finding the ratio, the pieces and their exact offsets is the "matching" part; the
rest is audio plumbing. The code is split the same way: `engine/features.py`, `engine/align.py`,
`engine/audio.py`, orchestrated by `engine/pipeline.py`.

## Pipeline (progress-bar stages in `engine/progress.py`)

| # | Stage | Share of the bar | What happens |
|---|---|---|---|
| 1 | Checking the videos | 3 % | `ffprobe` both files, validate (same file? audio present? folder writable? free space?). |
| 2 | Scanning both videos | 68 % | Both videos are decoded **in parallel** to tiny pictures (below). This is the slow part: it reads every frame of both files once. |
| 3 | Matching the scenes | 4 % | `align()`: speed ratio, coarse + fine search, Viterbi, refinement. Pure NumPy, seconds. |
| 4 | Finding the exact cut points | 2 % | Each piece boundary is snapped to the hard picture cut in the dub. |
| 5 | Preparing the audio | 9 % | Both audio tracks decoded in parallel to raw 48 kHz PCM files on disk. |
| 6 | Writing the final video | 14 % | Audio mixed block by block, piped to `ffmpeg`, which copies the original video and muxes. |

The bar only ever moves forward, shows the stage and "Step x of 6", and estimates the time left from a smoothed
speed once at least 3 % is done.

## 1. Picture fingerprints (`features.py`)

* Each video is decoded once to **16×16 grey thumbnails at 10 per second**. `cropdetect` first removes black bars
  (so a letterboxed dub matches a full-frame original), then only the **middle of the frame** is kept
  (`crop=iw*0.7:ih*0.62:iw*0.15:ih*0.15`) so corner logos, channel bugs and burned-in subtitles are ignored.
* `-hwaccel auto` is tried first and the CPU path is the automatic fallback. A GPU run that returns too few frames
  is rejected.
* Each thumbnail is turned into a vector with zero mean and unit length, so the **dot product of two thumbnails is
  their correlation**. Flat frames (black, fades) have no information and become zero vectors: they neither help nor
  hurt a match.

Raising the rate to 15 or 20 per second was tried and gave no better accuracy, so it stays at 10.

## 2. Speed ratio (`align.pick_ratio`)

A dub made from a 25 fps (PAL) master of a 23.976 fps film plays 4.27 % faster. Open Dubbing tests the candidates
`1`, `25/23.976`, `23.976/25`, `25/24`, `24/25` on long windows (12–40 s, adaptive to the dub length) and scores each
with the 75th percentile of the window correlations. A candidate other than 1 must beat 1 by a margin (0.01). The
winner is refined by fitting the slope of matched positions and **quantised** to `48000 / round(48000 / r)`, so
that ffmpeg's `asetrate` can reproduce exactly the same ratio when the dub audio is stretched back (this also
undoes the pitch change).

## 3. Search (`coarse_search`, `fine_matches`)

* **Coarse:** 8-second windows of the dub (every 4th thumbnail, i.e. 2.5 per second) are correlated against the
  whole original with diagonal sums. Peaks become candidate offsets.
* **Fine:** the candidate offsets are examined at full thumbnail rate (10 per second) to find where each one is
  really valid.

## 4. Choosing the path (`viterbi`)

For every dub second, each candidate offset has a score (how well the pictures agree), and there is one extra
state, **"not in the original"** (a censor card, a dub-only logo). A Viterbi pass picks the best sequence:

* staying on the same offset is free;
* a **cut** (jump to a later offset) costs `SWITCH_PENALTY = 4.0`, roughly one second of evidence, so a 2-frame
  blip never creates a cut;
* jumping **back** costs `BACK_PENALTY = 12`, because scenes in a censored dub are almost always in order;
* prefix/suffix maxima make each step O(K) instead of O(K²), which keeps hour-long films fast and small.

Stretches that came out unmatched, out of order or weak are **re-searched** once, first between the neighbouring
pieces (accepted at correlation ≥ 0.6), then globally (≥ 0.7). If under 20 % of the dub can be matched, Open Dubbing
stops with "these two videos don't seem to be the same film" instead of guessing.

## 5. Exact placement (`recenter`, `refine_offset`, `snap_to_cut`)

A 10-per-second fingerprint places a piece to within a few frames; lip-sync needs better.

1. **Re-centre:** the best integer-sample offset within ±8 samples of the Viterbi's choice (fixes a neighbouring
   candidate being picked for a short piece).
2. **Sub-sample refinement:** linear interpolation between thumbnails, inliers only, edges trimmed, ±2 samples.
3. **Cut snapping:** at each boundary the dub is decoded around the cut (`-ss`, 1.6 s, `showinfo` at 64×36) and the
   boundary is snapped to the strongest frame-to-frame jump within ±0.45 s, if that jump is clearly a hard cut.

On generated films, the end result is within a few tens of milliseconds (median about 11 ms, worst case 45–65 ms)
of the truth.

## 6. Audio (`audio.py`)

* Both audio tracks are decoded to **raw 48 kHz 16-bit files on disk** and read through memory maps, so a
  two-hour 5.1 film never has to sit in RAM.
* The dub is stretched back by the speed ratio when needed.
* `plan_output` turns the pieces into output segments on the original timeline (on overlaps the earlier piece wins).
* Output is built in **20-second blocks**: original audio everywhere, dub audio inside segments. Where the two
  meet there is a **40 ms cross-fade** so there are no clicks. The gap audio gets a gain that matches its loudness
  to the dub's (clamped to 0.25–4×; `level_gain`).
* The blocks are piped into `ffmpeg`, which maps the original video (stream copy), the new audio (AAC 192 k stereo /
  384 k 5.1), optionally the original audio, and the original's subtitles, attachments, chapters and metadata. The
  language tag is taken from the dub. The file is written as `output.partial.mkv` and renamed when complete.

## Safety and failure handling

* The inputs are only read. A temporary folder `.open-dubbing-tmp-*` is created **inside the export folder** (same disk,
  so the final rename is instant); it is removed in a `finally` block (retried on Windows, where antivirus can hold
  files briefly).
* Cancel: one `CancelToken` is shared by every stage; cancelling kills the running ffmpeg processes and unwinds.
  Nothing is left behind.
* Errors are `OpenDubbingError`s with a plain-language message and a technical `details` string (shown behind
  *Show Details*).
* Free disk space is estimated before starting:
  `(original + 1.05 × dub duration) × 48000 × channels × 2 bytes + 1.02 × original size + 200 MB`.

## Verify

`engine/verify.py` reads a finished video and reports; it never writes anything and never changes the matching.

* **File**: `ffprobe` (tracks, language tag, length). **Picture**: the first video stream is decoded to `null` and the
  decoder's messages are counted (`-skip_frame nokey` for the quick check, every frame with `deep`).
* **Audio**: the first audio track is read as 8 kHz mono and reduced to a loudness value every 50 ms (a few hundred
  KB for a whole film). Digital silence (below -80 dB) of 1.5 s or more away from the first and last 3 s is a
  possible dropout; more than 0.2 % of samples near full scale is possible clipping. The decoded length is compared
  with the file length (warn above 0.4 s, fail above 2 s).
* **Scene matching** (only right after a job): the picture-match score of every dub piece; below 0.65 is flagged.
* **Lip sync (estimate)**: with the original as reference, every 60 s a 20 s window of the finished video's
  loudness is slid over the original's loudness within +-1.5 s, and the best normalised correlation is kept. A window
  counts only if the correlation is at least 0.5 (otherwise "not measured"); it is in sync if the offset is within
  +-100 ms. With the job's alignment at hand only windows mostly inside dubbed parts are used (the original-audio parts
  are in sync by construction). Fewer than 3 conclusive windows -> "not measured". Dialogue-only films often end up
  there, because speech in two languages does not correlate. This is **not** a lip-movement analysis.
* The score (0-100) is `100 - 40 per failed check - 12 per warning`, used only for the gauge. Constants are at the top of the file.

## Tests

| File | Covers |
|---|---|
| `tests/test_align.py` | ratio detection, cuts, a moved scene, a dub-only intro, unrelated videos, cancel, Viterbi behaviour: on synthetic footage, no ffmpeg needed |
| `tests/test_audio.py` | output planning, mixing and cross-fades, clipping, level matching |
| `tests/test_helpers.py` | file naming, progress monotonicity, formatting |
| `tests/test_end_to_end.py` | full jobs on generated films (cut dub; PAL + letterboxed dub), output checked second by second against the known truth; cancel; error cases; CLI |
| `tests/test_verify.py` | loudness maths, silence runs, sync estimate on synthetic envelopes (no ffmpeg), report text and score; a real result checked end to end |
| `tests/test_gui.py` | the window offscreen: every progress state, bad files, a full job and a cancel through the UI, the report window, confetti, the result buttons |

`python -m open_dubbing --self-test` runs the same kind of end-to-end check inside the installed app, so a built exe can prove
itself on the user's machine.
