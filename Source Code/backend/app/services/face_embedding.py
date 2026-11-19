"""Trusted server-side enrollment pipeline: image bytes -> validated embedding.

The uploaded image only ever exists in memory inside analyze_upload(); it is
never written to disk, logged, or returned. Only the embedding (plus
non-biometric quality diagnostics) leaves this module.
"""
from __future__ import annotations

import io
import threading
import time

from ..config import settings
from . import aiu_face_core as core

PROVIDER_DLIB = "dlib"
MODEL_VERSION = core.MODEL_VERSION

# Accept only what getUserMedia/canvas and phone cameras produce.
_MAGIC = ((b"\xff\xd8\xff", "JPEG"), (b"\x89PNG\r\n\x1a\n", "PNG"))
_ALLOWED_FORMATS = {"JPEG", "PNG"}

_rate_lock = threading.Lock()
_attempts: dict[int, list[float]] = {}


class EnrollmentImageError(Exception):
    def __init__(self, code: str, message: str, status: int = 422):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def provider_available() -> bool:
    return settings.FACE_EMBEDDING_PROVIDER == PROVIDER_DLIB and core.engine_available()


def real_enrollment_available() -> bool:
    return provider_available()


def check_rate_limit(user_id: int, now: float | None = None) -> None:
    """Per-user attempts per hour (in-memory, same single-instance scope as rate_limit.py)."""
    now = now if now is not None else time.time()
    with _rate_lock:
        recent = [t for t in _attempts.get(user_id, []) if t > now - 3600]
        if len(recent) >= settings.FACE_ENROLL_MAX_ATTEMPTS_PER_HOUR:
            _attempts[user_id] = recent
            raise EnrollmentImageError("rate_limited", "Too many enrollment attempts. Try again later.", 429)
        recent.append(now)
        _attempts[user_id] = recent


def reset_rate_limits() -> None:  # test helper
    with _rate_lock:
        _attempts.clear()


def decode_image(data: bytes):
    """Validate real content (magic bytes, decodability, size) and return RGB uint8, EXIF-rotated, <=1280px."""
    if not data:
        raise EnrollmentImageError("empty_image", "No image was received")
    if len(data) > settings.FACE_ENROLL_MAX_IMAGE_BYTES:
        raise EnrollmentImageError("image_too_large", "Image is too large", 413)
    if not any(data.startswith(m) for m, _ in _MAGIC):
        raise EnrollmentImageError("unsupported_format", "Only JPEG or PNG images are accepted", 415)
    import numpy as np
    from PIL import Image, ImageOps, UnidentifiedImageError
    Image.MAX_IMAGE_PIXELS = settings.FACE_ENROLL_MAX_PIXELS  # decompression-bomb guard (raises above 2x)
    try:
        with Image.open(io.BytesIO(data)) as probe:
            if probe.format not in _ALLOWED_FORMATS:
                raise EnrollmentImageError("unsupported_format", "Only JPEG or PNG images are accepted", 415)
            if probe.width * probe.height > settings.FACE_ENROLL_MAX_PIXELS:
                raise EnrollmentImageError("image_too_large", "Image dimensions are too large", 413)
            probe.verify()
        with Image.open(io.BytesIO(data)) as im:
            im.load()
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((1280, 1280))
            return np.asarray(im, dtype=np.uint8).copy()
    except EnrollmentImageError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError, SyntaxError):
        raise EnrollmentImageError("invalid_image", "The image is corrupted or could not be read")


def analyze_upload(data: bytes, want_thumbnail: bool = False):
    """Image bytes -> (FaceAnalysis, thumbnail JPEG bytes | None). Raises EnrollmentImageError with a stable code.
    The thumbnail is produced only when asked for (profile photo is enabled), from the in-memory image."""
    if not provider_available():
        raise EnrollmentImageError("provider_unavailable", "Face enrollment is not available on this server", 503)
    img = decode_image(data)
    try:
        try:
            result = core.analyze_single_face(img, jitters=settings.FACE_ENROLL_JITTERS)
        except core.FaceCoreError as exc:
            raise EnrollmentImageError(exc.code, exc.message)
        if result.quality < settings.FACE_MIN_QUALITY:
            raise EnrollmentImageError("low_quality", _quality_hint(result.details.get("scores", {})))
        thumb = None
        if want_thumbnail:
            from . import face_profiles
            thumb = face_profiles.make_thumbnail(img)
        return result, thumb
    finally:
        del img  # drop the pixel buffer promptly


def _quality_hint(scores: dict) -> str:
    worst = min(scores, key=scores.get) if scores else None
    hints = {
        "size": "Move closer so your face fills more of the frame.",
        "sharpness": "The photo is blurry. Hold still and retake.",
        "brightness": "The lighting is too dark or too bright. Face a light source.",
        "contrast": "The image is too flat. Improve the lighting.",
        "pose": "Look straight at the camera with your head level.",
    }
    return "Capture quality too low. " + hints.get(worst, "Retake the photo.")
