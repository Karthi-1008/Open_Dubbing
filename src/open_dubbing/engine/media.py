"""Reading basic facts about a video file with ffprobe."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Optional

from .errors import MediaError
from .tools import CancelToken, Tools

LANGUAGE_NAMES = {
    "tam": "Tamil", "ta": "Tamil", "tel": "Telugu", "te": "Telugu", "hin": "Hindi", "hi": "Hindi",
    "mal": "Malayalam", "ml": "Malayalam", "kan": "Kannada", "kn": "Kannada", "ben": "Bengali",
    "mar": "Marathi", "guj": "Gujarati", "pan": "Punjabi", "urd": "Urdu", "eng": "English", "en": "English",
    "jpn": "Japanese", "ja": "Japanese", "kor": "Korean", "ko": "Korean", "chi": "Chinese", "zho": "Chinese",
    "spa": "Spanish", "fre": "French", "fra": "French", "ger": "German", "deu": "German", "ita": "Italian",
    "por": "Portuguese", "rus": "Russian", "ara": "Arabic", "tha": "Thai", "ind": "Indonesian",
}


@dataclass
class MediaInfo:
    path: str
    vidx: int               # index of the main video stream
    aidx: int               # index of the first audio stream (-1 if none)
    width: int
    height: int
    fps: float
    duration: float         # seconds
    start: float            # container start time, seconds
    channels: int
    n_audio: int
    audio_lang: str         # ISO 639 tag of the first audio track, "" if unknown
    size: int               # bytes

    @property
    def has_audio(self) -> bool:
        return self.aidx >= 0

    @property
    def language_name(self) -> str:
        return LANGUAGE_NAMES.get(self.audio_lang.lower(), "")

    def describe(self) -> str:
        """Short human line, e.g. '1:58:22  ·  1920×1080  ·  4.2 GB'."""
        d = int(round(self.duration))
        h, m, s = d // 3600, d % 3600 // 60, d % 60
        dur = f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"
        return f"{dur}  ·  {self.width}×{self.height}  ·  {human_size(self.size)}"


def human_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"  # pragma: no cover


def _rate(x: Optional[str]) -> float:
    try:
        n, d = (x or "0/0").split("/")
        return float(n) / float(d) if float(d) else 0.0
    except (ValueError, ZeroDivisionError):
        return 0.0


def probe(tools: Tools, path: str, token: Optional[CancelToken] = None) -> MediaInfo:
    name = os.path.basename(path)
    if not os.path.isfile(path):
        raise MediaError(f"File not found: {name}")
    rc, out, err = tools.run([tools.ffprobe, "-v", "error", "-show_streams", "-show_format",
                              "-of", "json", path], token)
    if rc != 0:
        raise MediaError(f"“{name}” could not be opened as a video.", err.decode("utf-8", "replace"))
    try:
        j = json.loads(out.decode("utf-8", "replace"))
    except ValueError as e:
        raise MediaError(f"“{name}” could not be read.", str(e)) from e
    streams = j.get("streams", [])
    fmt = j.get("format", {})
    vids = [s for s in streams if s.get("codec_type") == "video"
            and not s.get("disposition", {}).get("attached_pic")]
    auds = [s for s in streams if s.get("codec_type") == "audio"]
    if not vids:
        raise MediaError(f"“{name}” has no video picture.")
    v = vids[0]
    a = auds[0] if auds else {}
    fps = _rate(v.get("avg_frame_rate")) or _rate(v.get("r_frame_rate")) or 25.0
    try:
        dur = float(fmt.get("duration") or v.get("duration") or 0)
    except ValueError:
        dur = 0.0
    if dur <= 0:
        raise MediaError(f"The length of “{name}” could not be read.")
    try:
        start = float(fmt.get("start_time") or 0)
    except ValueError:
        start = 0.0
    lang = (a.get("tags") or {}).get("language", "") if a else ""
    return MediaInfo(
        path=path, vidx=int(v["index"]), aidx=int(a["index"]) if a else -1,
        width=int(v.get("width") or 0), height=int(v.get("height") or 0), fps=fps, duration=dur,
        start=start, channels=int(a.get("channels") or 2) if a else 0, n_audio=len(auds),
        audio_lang="" if lang in ("und", "unk") else lang,
        size=int(fmt.get("size") or os.path.getsize(path)))
