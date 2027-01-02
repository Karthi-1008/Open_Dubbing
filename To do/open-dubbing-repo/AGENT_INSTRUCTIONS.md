# Instructions for the agent: publish Open Dubbing and produce the Windows exe

You are given this repository as a zip. The owner wants to **upload it to GitHub and have a working
`OpenDubbing.exe` attached to a GitHub Release**. Follow this file top to bottom. Do not skip the verification
steps; the owner cannot debug a broken exe.

## 0. What you need to know first

* Open Dubbing is a Windows desktop app (Python + PySide6 + FFmpeg). The **exe can only be built on Windows**.
  The zip you received contains **no exe and no FFmpeg** on purpose. The build downloads an LGPL FFmpeg
  and bundles it.
* The Windows build scripts (`scripts/*.ps1`, `build.bat`) and the GitHub workflows were written and
  reviewed carefully, but **they were not run on Windows by the author** (the author only had Linux).
  The engine, the tests and a frozen PyInstaller build were run on Linux before the last UI revision
  (33 tests passed).
* **Two revisions were written without being executed** (reviewed by reading only):
  1. the UI redesign: step indicator, swap button, drop-anywhere, shortcuts, focus rings, finished-state buttons,
     fade-in (`gui/widgets.py`, `gui/main_window.py`, `gui/icons.py`);
  2. the **Verify** feature: `engine/verify.py`, the `verify` CLI command, `gui/report.py` (report window, gauge,
     result strip), `gui/fx.py` (confetti), `VerifyThread` in `gui/worker.py`, the Verify/Copy/Play/New buttons,
     the "Check a video…" link, and the GitHub Pages site in `site/` with `.github/workflows/pages.yml`.

  **The first CI run (Ubuntu tests + Windows build) is the real test.** The suite should now have **50 tests**
  (36 before, plus 9 pure-number tests and 2 end-to-end tests in `tests/test_verify.py`, plus 3 GUI tests).
  If something fails, fix the cause in the new files first; do not touch the matching constants in
  `src/open_dubbing/engine/align.py`. `engine/verify.py` is only a reader of finished files, so a failure there
  never endangers the dubbing engine. Section 6 lists other likely causes. Fix the cause, keep the rest as it is.
* Run `python -m pyflakes src tests scripts packaging` first (CI does the same): a typo or an unused name is the most
  likely kind of mistake in code that was never run.
* Two routes. **Route A (GitHub Actions) is preferred** because it needs nothing installed on the owner's PC.
  Use Route B if Actions is unavailable or the owner wants a local build.

Needed tools: `git`, and for Route A the GitHub CLI `gh` (logged in: `gh auth status`). For Route B also a
64-bit Python 3.10+ on Windows (3.12 recommended) with internet.

## 1. Look before you start (2 minutes)

```bash
unzip open-dubbing-repo.zip && cd open-dubbing-repo        # or wherever the zip was extracted
ls                                                # README.md, AGENT_INSTRUCTIONS.md, pyproject.toml, src/, tests/, ...
grep -n "__version__" src/open_dubbing/__init__.py     # __version__ = "1.0.0"
grep -n "^## \[" CHANGELOG.md                     # the top entry must match that version
```

The release version is the single line in `src/open_dubbing/__init__.py`. The Git tag must be `v` + that version
(`v1.0.0`); the release workflow refuses to build if they differ.

## 2. Route A: GitHub Actions builds and publishes the exe (recommended)

### 2.1 Create the repository and push

Pick a repository name (suggestion: `open-dubbing`) and whether it is public or private. Ask the owner only if they
have not said.

```bash
git init -b main
gh repo create open-dubbing --public --source . --remote origin --description "Fill the gaps of a dubbed video with the original audio (Windows app)"
SLUG=$(gh repo view --json nameWithOwner -q .nameWithOwner)    # e.g. owner/open-dubbing
sed -i "s#OWNER/REPO#$SLUG#g" README.md                        # fixes the badge and download links
OWNER_LC=$(echo "$SLUG" | cut -d/ -f1 | tr 'A-Z' 'a-z'); REPO_NAME=$(echo "$SLUG" | cut -d/ -f2)
sed -i "s#OWNER\.github\.io/REPO#${OWNER_LC}.github.io/${REPO_NAME}#g" README.md   # the website link
git add -A
git commit -m "Open Dubbing 1.0.0"
git push -u origin main
```

PowerShell version of the `sed` line:

```powershell
$slug = gh repo view --json nameWithOwner -q .nameWithOwner
[IO.File]::WriteAllText("README.md", ((Get-Content README.md -Raw) -replace 'OWNER/REPO', $slug), (New-Object Text.UTF8Encoding($false)))
$o, $r = $slug.Split('/'); $o = $o.ToLower()
[IO.File]::WriteAllText("README.md", ((Get-Content README.md -Raw) -replace 'OWNER\.github\.io/REPO', "$o.github.io/$r"), (New-Object Text.UTF8Encoding($false)))
```

Check that nothing unwanted is tracked: `git ls-files | grep -E "^(vendor|dist|build)/"` must print nothing.

### 2.2 Wait for CI to pass

Pushing to `main` starts **CI** (`.github/workflows/ci.yml`): an Ubuntu job (lint + all tests, including the
end-to-end ones) and a Windows job (builds the exe and runs its self-test).

```bash
gh run list --limit 3
gh run watch            # pick the CI run; exits non-zero if it fails
```

Both jobs must be green before you tag. If the Windows job fails, read section 6, fix, commit, push, repeat.

### 2.3 Tag the release

```bash
git tag v1.0.0
git push origin v1.0.0
```

This starts **Release** (`.github/workflows/release.yml`) on a Windows runner. It checks the tag against the code
version, installs the pinned requirements, downloads FFmpeg (LGPL build) and verifies its checksum, runs the
tests, builds the single-file exe and the portable folder with PyInstaller, **runs the built exe's self-test**
(a complete job on a generated test film; the build fails if it does not pass), and then creates the GitHub
Release `Open Dubbing v1.0.0` with these files:

| File | What it is |
|---|---|
| `OpenDubbing-1.0.0-win64.exe` | the app, one file, double-click |
| `OpenDubbing-1.0.0-win64-portable.zip` | the same app as a folder (starts faster) |
| `SHA256SUMS.txt` | checksums of the two files above |

```bash
gh run watch                       # choose the Release run
gh release view v1.0.0             # the three assets must be listed
```

### 2.4 Verify the downloaded exe (do this, it takes a minute)

On any Windows PC (or in the Windows runner):

```powershell
gh release download v1.0.0 --pattern "*.exe" --pattern "SHA256SUMS.txt" --dir check
cd check
Get-FileHash OpenDubbing-1.0.0-win64.exe -Algorithm SHA256         # must equal the line in SHA256SUMS.txt
$p = Start-Process .\OpenDubbing-1.0.0-win64.exe -ArgumentList '--self-test','--self-test-report','report.txt' -Wait -PassThru
$p.ExitCode                                                    # must be 0
Get-Content report.txt | Select-Object -Last 3                 # ends with: SELF-TEST PASSED
```

(The exe is a window app, so it prints nothing to the console; the report file and the exit code are the result.
`OpenDubbing.exe --self-test --quick` only checks FFmpeg and the window, in a few seconds.)

Optionally start the exe normally and confirm the window opens, then close it.

## 3. Route B: build on a Windows PC

```bat
build.bat
```

(or `powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1`; add `-Full` to also run the slow tests.)

It prints each step. At the end, `dist\release\` contains the exe, the portable zip, `SHA256SUMS.txt`,
`RELEASE_NOTES.md` and the self-test reports (`selftest-*.txt`). The script stops with an error if any step,
including the self-test, fails. Then publish:

```bash
gh release create v1.0.0 dist/release/OpenDubbing-1.0.0-win64.exe dist/release/OpenDubbing-1.0.0-win64-portable.zip dist/release/SHA256SUMS.txt --title "Open Dubbing v1.0.0" --notes-file dist/release/RELEASE_NOTES.md
```

Or, in the browser: repository → *Releases* → *Draft a new release* → tag `v1.0.0` → drag the three files in →
paste `RELEASE_NOTES.md` → *Publish*.

## 4. Releasing later versions

1. Change `__version__` in `src/open_dubbing/__init__.py`.
2. Add a section at the top of `CHANGELOG.md` with the heading `## [X.Y.Z] - YYYY-MM-DD` (the release notes are
   cut from it automatically).
3. Commit, push, wait for CI, then `git tag vX.Y.Z && git push origin vX.Y.Z`.

## 5. Rules for any change you make

* **FFmpeg must stay the LGPL build** (`win64-lgpl-shared`). Never switch to a `gpl` build; that would change the
  licence of what the owner distributes. Open Dubbing does not re-encode video, so it needs no GPL encoder.
* Do not turn on UPX, and do not make the exe a console app. UPX increases antivirus false positives; the app
  is intentionally a window app.
* Do not add settings files, logs, JSON, telemetry or network calls. The app is deliberately stateless.
* Do not edit `src/open_dubbing/engine/` constants (`SWITCH_PENALTY`, thresholds, `FEATURE_FPS`, ...) unless you re-run
  the full tests (`python -m pytest -q`) and they pass. They were tuned on real and synthetic films.
* Never commit `vendor/`, `dist/`, `build/`, `.venv*` (they are in `.gitignore`).
* Keep the pinned versions in `requirements-build.txt` together (PySide6, numpy, PyInstaller); bump them in one
  change and run the full tests plus the exe self-test.

## 6. Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| `get_ffmpeg.ps1`: HTTP 403 / rate limit | GitHub API limit. Set `GITHUB_TOKEN` (Actions already does) or set `FFMPEG_URL` to a direct zip. |
| `get_ffmpeg.ps1`: "Could not find a win64 LGPL shared build" | The BtbN release layout changed. Open https://github.com/BtbN/FFmpeg-Builds/releases/tag/latest, copy the link of a file named `ffmpeg-n<ver>-latest-win64-lgpl-shared-<ver>.zip`, and set `FFMPEG_URL` to it (optionally `FFMPEG_SHA256`). In Actions, add it as `env:` on the build step. |
| "Checksum mismatch" | Partial or changed download. Run again. If it persists, set `FFMPEG_URL` to a different file and `FFMPEG_SHA256` to its hash. |
| `build_windows.ps1`: "Command failed ... python" / not 64-bit | Install 64-bit Python 3.12 from python.org and pass `-Python "C:\Path\to\python.exe"`. |
| PyInstaller: `ModuleNotFoundError` for a Qt module at run time | The spec excludes unused Qt modules in `EXCLUDES` (`packaging/open_dubbing.spec`). Remove the named module from that list. |
| Self-test fails | Open `dist\release\selftest-single-file.txt` (the report). "ffmpeg not found" means FFmpeg was not bundled: check `vendor\ffmpeg\ffmpeg.exe` exists and the spec found it. "wrong" > 0 or a sync error means the engine changed; revert the change. |
| Self-test passes but the exe is deleted or does nothing on the owner's PC | Antivirus quarantine (unsigned exe). Restore it and add an exception, or send the portable zip. Code signing (e.g. SignPath, Azure Trusted Signing) is the real fix and out of scope here. |
| Release workflow: "Tag is vX but src/open_dubbing/__init__.py says Y" | Version and tag differ. Fix the version, commit, delete the tag (`git push --delete origin vX`, `git tag -d vX`) and tag again. |
| Release job is green but there is no Release | Workflow permissions. Repository → Settings → Actions → General → *Workflow permissions* → *Read and write*. Re-run the job. Check that the tag name starts with `v`. |
| `git push` of the tag does nothing | The tag already exists. Use a new version, or delete the tag first (above). |
| CI Ubuntu job: Qt can't load `libEGL`/`libxkbcommon` | Add the missing package to the `apt-get install` line in `ci.yml`. |
| Windows test failures about file paths or locked files | Run `python -m pytest -q -x` locally and read the first failure. Tests use `tmp_path`; a locked temp folder usually means an ffmpeg process did not exit. |

## 7. Done means

- [ ] CI is green on `main` (both jobs).
- [ ] The GitHub Release `Open Dubbing v<version>` exists with the `.exe`, the `-portable.zip` and `SHA256SUMS.txt`.
- [ ] The downloaded exe's checksum matches `SHA256SUMS.txt`, and `--self-test` exits with 0 and ends with
      `SELF-TEST PASSED`.
- [ ] The README on GitHub shows the banner, the app illustration and the timeline (they are SVG files in
      `docs/assets/`), the Mermaid diagram renders, and the download buttons open the latest release.
      (`docs/assets/app-preview.svg` is a drawn illustration, not a screenshot. Optionally replace it with a real
      screenshot of the exe and change the one `<img>` line in `README.md`.)
- [ ] You told the owner: the release link, the SmartScreen note ("More info → Run anyway"), and anything that
      did not work.

If something cannot be completed, say exactly which step failed and what you saw. Do not claim success without the
self-test result.

## 8. GitHub Pages website (optional, recommended)

The site is plain HTML, CSS and JavaScript in `site/`; there is no build step. `.github/workflows/pages.yml` copies it,
adds the SVG illustrations from `docs/assets/` and writes the repository name into every link (`OWNER/REPO` in
the HTML files is replaced by `$GITHUB_REPOSITORY` during the workflow, so nothing needs editing in `site/`).

1. Push to `main`. The workflow runs when `site/**` or `docs/assets/**` change, and can also be started by hand
   (Actions -> Pages -> Run workflow).
2. One time only, an owner must set **Settings -> Pages -> Build and deployment -> Source: GitHub Actions**
   (`gh api -X POST repos/$SLUG/pages -f build_type=workflow` does the same; ignore "already exists").
3. Open `https://<owner>.github.io/<repo>/` and check: the hero picture loads, the "See what gets filled" boxes
   change the bars, the FAQ opens, the Download buttons open the latest release, `/nonsense` shows the 404 page.
4. Do not claim the site is live until the workflow run is green.
