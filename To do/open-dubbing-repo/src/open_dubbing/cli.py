"""Command-line interface (same engine as the app), handy for scripting and testing.

    python -m open_dubbing --cli ORIGINAL DUB [-o FOLDER]
    python -m open_dubbing --cli verify RESULT [--original ORIGINAL] [--deep]
"""
from __future__ import annotations

import argparse
import os
import sys
import time

from . import __version__
from .engine import Cancelled, CancelToken, JobOptions, OpenDubbingError, Tools, run_job, verify


def verify_main(argv) -> int:
    """``verify RESULT [--original ORIGINAL]``: check a finished video (file, picture, sound, sync estimate)."""
    ap = argparse.ArgumentParser(prog="open-dubbing verify",
                                 description="Check a finished video: file, picture, sound and an estimate of "
                                             "the dub's timing against the original.")
    ap.add_argument("result", help="the finished video to check")
    ap.add_argument("--original", help="the original video; enables the sync estimate")
    ap.add_argument("--deep", action="store_true", help="decode every frame (slower, finds more)")
    a = ap.parse_args(argv)
    tty = sys.stdout.isatty()

    def on_progress(x, label):
        line = f"{label:<32} {x * 100:5.1f}%"
        print(("\r" + line.ljust(60)) if tty else line, end="" if tty else "\n", flush=True)

    try:
        report = verify(Tools.discover(), a.result, reference=a.original, deep=a.deep, on_progress=on_progress)
    except KeyboardInterrupt:
        print("\ncancelled")
        return 130
    except OpenDubbingError as e:
        print(f"\nERROR: {e.message}")
        return 1
    print("\n" + report.to_text())
    return {"pass": 0, "warn": 0, "fail": 2}[report.verdict]


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "verify":
        return verify_main(argv[1:])
    ap = argparse.ArgumentParser(prog="open-dubbing", description="Put a dub's audio onto the full uncut "
                                 "original video, filling every missing part with the original audio.")
    ap.add_argument("original", help="the complete, uncut video (with its original audio)")
    ap.add_argument("dub", help="the dubbed video (may be cut, censored or trimmed)")
    ap.add_argument("-o", "--output-dir", help="export folder (default: the original's folder)")
    ap.add_argument("--name", help="output file name (default: '<original> - <Language>.mkv')")
    ap.add_argument("--keep-original-audio", action="store_true", help="also keep the original audio track")
    ap.add_argument("--no-level-match", action="store_true", help="keep the gaps at their original volume")
    ap.add_argument("--no-gpu", action="store_true", help="don't use GPU video decoding")
    ap.add_argument("--codec", choices=["aac", "ac3", "flac"], default="aac")
    ap.add_argument("--ratio", type=float, help="force the speed ratio (e.g. 1.04271 for PAL)")
    ap.add_argument("-v", "--verbose", action="store_true", help="print details")
    ap.add_argument("--version", action="version", version=f"Open Dubbing {__version__}")
    a = ap.parse_args(argv)

    out_dir = a.output_dir or os.path.dirname(os.path.abspath(a.original))
    opts = JobOptions(original=a.original, dub=a.dub, output_dir=out_dir, output_name=a.name,
                      keep_original_audio=a.keep_original_audio, level_match=not a.no_level_match,
                      hwaccel=not a.no_gpu, codec=a.codec, ratio=a.ratio)
    tty = sys.stdout.isatty()

    def on_progress(u):
        eta = "" if u.eta_seconds is None else f"  ~{int(u.eta_seconds // 60)}:{int(u.eta_seconds % 60):02d} left"
        line = f"[{u.step}/{u.steps}] {u.stage:<30} {u.fraction * 100:5.1f}%{eta}"
        print(("\r" + line.ljust(78)) if tty else line, end="" if tty else "\n", flush=True)

    def log(msg):
        if a.verbose:
            print(("\n" if tty else "") + msg, flush=True)

    token = CancelToken()
    t0 = time.monotonic()
    try:
        res = run_job(opts, on_progress=on_progress, token=token, log=log)
    except KeyboardInterrupt:
        token.cancel()
        print("\ncancelled")
        return 130
    except Cancelled:
        print("\ncancelled")
        return 130
    except OpenDubbingError as e:
        print(f"\nERROR: {e.message}")
        if a.verbose and e.details:
            print(e.details)
        return 1
    print(f"\nDone in {(time.monotonic() - t0) / 60:.1f} min -> {res.output_path}")
    print(f"Dub audio covers {res.dub_coverage:.1%} of the film; {res.gaps} part(s) use the original audio.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
