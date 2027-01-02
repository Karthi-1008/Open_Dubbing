# Handoff for the coding agent

This zip holds the folder `open-dubbing-repo/` (the GitHub repo). **Nothing in it was run, built or tested**; it was
written and checked by reading only. Start with `open-dubbing-repo/AGENT_INSTRUCTIONS.md`: it has the exact steps
(publish, CI, exe build, release, website) and the troubleshooting table. The public `README.md` is inside the repo.

## What is new in this version
| Part | Files |
|---|---|
| **Verify engine**: file, picture, sound, picture/sound length, scene-match confidence, sync *estimate* | `src/open_dubbing/engine/verify.py`, exported in `engine/__init__.py` |
| CLI: `python -m open_dubbing --cli verify RESULT [--original ORIGINAL] [--deep]` | `src/open_dubbing/cli.py` |
| Report window: score gauge, film strip (dub vs original), check rows, copy report | `src/open_dubbing/gui/report.py` |
| Confetti burst at the finish | `src/open_dubbing/gui/fx.py` |
| Verify thread | `VerifyThread` in `src/open_dubbing/gui/worker.py` |
| Buttons **Play · Verify · Copy · New**, "Check a video…" link, `Ctrl+Shift+V` | `src/open_dubbing/gui/main_window.py`, new icons in `gui/icons.py` |
| Tests (50 expected: 36 + 14 new) | `tests/test_verify.py`, last three tests in `tests/test_gui.py` |
| **GitHub Pages site** (plain HTML/CSS/JS, no build) | `site/` (`index.html`, `style.css`, `app.js`, `404.html`, `robots.txt`) |
| Pages deploy workflow | `.github/workflows/pages.yml` |
| README, HOW_IT_WORKS, CHANGELOG, agent steps updated | `README.md`, `docs/HOW_IT_WORKS.md`, `CHANGELOG.md`, `AGENT_INSTRUCTIONS.md` |

Already in the repo from earlier work: the dubbing engine (`engine/`), the app window, packaging, CI and release
workflows, the SVG illustrations in `docs/assets/`. The project was renamed from DubFill to **Open Dubbing**
(package `open_dubbing`, exe `OpenDubbing.exe`).

## Choices I made (the plan left these open)
- "The plan" was read as the planned-features list: verify audio/video/lip sync, more professional UI/UX, creative
  buttons and features, README and GitHub Pages.
- **Lip sync cannot be measured exactly without a lip-reading model.** Verify gives an *estimate* by comparing the
  timing of music and effects with the original's, and says "not measured" when it cannot tell. The UI, README and
  site all say this. Do not describe it as a lip-sync guarantee.
- This agent README is at the zip root so the repo's own `README.md` stays the public one.
- The site uses `OWNER/REPO` in links; `pages.yml` replaces it with the real repository name while building.
  `README.md` needs the two `sed` commands in `AGENT_INSTRUCTIONS.md` step 2.1.
- Creative extras kept small and optional: confetti, animated gauge, hover tooltips on the strip, "Copied" feedback.

## Left to implement or verify
1. **Run CI first.** Expect possible small fixes in the new, never-run GUI code (`report.py`, `fx.py`,
   `main_window.py`) and in `tests/test_gui.py`. Run `python -m pyflakes src tests scripts packaging` before anything else.
2. Sync estimate thresholds (`engine/verify.py`, top of the file) were chosen by reasoning, not tuned on real films.
   Try it on a real dub and adjust `SYNC_MIN_CORR`, `SYNC_OK_S`, the window and step.
3. Dubs with several language tracks: only the first audio track is used. Planned: a track picker, and all tracks in one MKV.
4. A real lip-movement check (would need a model; not started).
5. Replace `docs/assets/app-preview.svg` with a real screenshot if wanted; add a screenshot of the report window.
6. Code signing for the exe.
7. Check the Pages site in a browser under the `/<repo>/` subpath after the first deploy (all paths are relative).
