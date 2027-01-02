"""Exceptions raised by the engine.

Every :class:`OpenDubbingError` carries a message written for the end user. The optional
``details`` text is technical (ffmpeg output, etc.) and is shown only on request.
"""
from __future__ import annotations


class OpenDubbingError(Exception):
    """A problem the user can understand and usually fix."""

    def __init__(self, message: str, details: str = ""):
        super().__init__(message)
        self.message = message
        self.details = details

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.message


class ToolsMissing(OpenDubbingError):
    """ffmpeg / ffprobe could not be found."""


class MediaError(OpenDubbingError):
    """A video could not be read, or is missing a stream we need."""


class MatchError(OpenDubbingError):
    """The two videos could not be matched to each other."""


class DiskSpaceError(OpenDubbingError):
    """Not enough free space for the temporary audio and the output."""


class Cancelled(Exception):
    """The user cancelled the job."""
