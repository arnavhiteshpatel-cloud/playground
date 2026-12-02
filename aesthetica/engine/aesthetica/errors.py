"""Typed engine errors.

Every error carries a machine-readable ``code`` (stable, used by the app and in ``limitations``),
a human-readable message and an optional ``details`` dict (never contains image data).
"""
from __future__ import annotations

from typing import Any, Optional


class AestheticaError(Exception):
    """Base class for all engine errors."""

    code: str = "engine_error"

    def __init__(self, message: str = "", code: Optional[str] = None, details: Optional[dict] = None):
        super().__init__(message or (code or self.code))
        if code:
            self.code = code
        self.message = message or self.code
        self.details = dict(details or {})

    def to_dict(self) -> dict[str, Any]:
        return {"type": type(self).__name__, "code": self.code, "message": self.message, "details": self.details}

    def __str__(self) -> str:  # pragma: no cover - trivial
        return f"[{self.code}] {self.message}"


class InputError(AestheticaError):
    """Problem with a user-supplied input file.

    Codes:
      not_found          path does not exist / not a regular file
      unreadable         permission or OS error while reading
      no_image_data      empty file, or a container without any decodable picture/stream
      unsupported_format content is not a supported image / video format
      corrupted          recognised format, but decoding failed (truncated, bad markers, ...)
      too_small          decoded image smaller than the minimum usable size
      too_large          exceeds the pixel budget (decompression-bomb protection)
      video_decode_failed  video container recognised but no frame could be decoded
      simulated_image    an image produced by aesthetica.simulate (never analysed)
    """

    code = "input_error"
    CODES = ("not_found", "unreadable", "no_image_data", "unsupported_format", "corrupted", "too_small",
             "too_large", "video_decode_failed", "simulated_image")


class ModelError(AestheticaError):
    """A model file is missing, fails verification or cannot be initialised."""

    code = "model_error"


class CancelledError(AestheticaError):
    """Raised when a cancel token is triggered while an analysis is running."""

    code = "cancelled"


class GeometryError(AestheticaError):
    """Camera / pose estimation could not produce a result (e.g. degenerate landmarks)."""

    code = "geometry_error"
