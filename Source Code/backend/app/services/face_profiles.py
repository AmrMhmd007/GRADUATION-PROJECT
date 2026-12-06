"""Per-person Face ID profile: a folder named after the person and (optionally) ONE enrollment photo.

* folder: the user's name as shown in the software, made filesystem-safe (letters/digits/-/_ kept, other
  characters become "_"). Names are made unique by user id order ("Sara", then "Sara-12"). No schema change.
* photo: only the FIRST/enrollment photo, downscaled and stored Fernet-encrypted (same key as face
  templates) under FACE_PROFILE_DIR, which is NOT the public /media folder. Door-time images are never
  captured or stored. It is deleted when the Face ID is revoked/disabled and replaced on re-enrollment.
  Off by default (FACE_STORE_ENROLLMENT_PHOTO=false); requires the matching consent text.
"""
from __future__ import annotations

import base64
import hashlib
import io
import os
import tempfile
from pathlib import Path

from .. import crypto
from ..config import settings

import re

THUMB_MAX = 480
MAX_FOLDER = 40


def slug(name: str) -> str:
    s = re.sub(r"[^\w\-]+", "_", (name or "").strip(), flags=re.UNICODE).strip("_.-")
    return s[:MAX_FOLDER] or "user"


def folder_names(users) -> dict:
    """{user_id: folder}. Deterministic: ordered by user id, case-insensitive uniqueness (macOS/Windows folders)."""
    used, out = set(), {}
    for u in sorted(users, key=lambda x: x.user_id):
        base = slug(u.name)
        cand = base
        if cand.lower() in used:
            cand = f"{base}-{u.user_id}"
        while cand.lower() in used:
            cand += "_"
        used.add(cand.lower())
        out[u.user_id] = cand
    return out


def _dir() -> Path:
    d = Path(settings.FACE_PROFILE_DIR)
    if not d.is_absolute():
        d = Path(__file__).resolve().parent.parent.parent / d
    return d


def _path(user_id: int) -> Path:
    return _dir() / f"{int(user_id)}.enc"


def make_thumbnail(rgb) -> bytes:
    """rgb: HxWx3 uint8 array already EXIF-rotated -> small JPEG bytes (metadata-free)."""
    from PIL import Image
    im = Image.fromarray(rgb)
    im.thumbnail((THUMB_MAX, THUMB_MAX))
    b = io.BytesIO()
    im.save(b, format="JPEG", quality=85)
    return b.getvalue()


def save_photo(user_id: int, jpeg: bytes) -> None:
    d = _dir()
    d.mkdir(parents=True, exist_ok=True)
    token = crypto.encrypt_blob(base64.b64encode(jpeg).decode("ascii"))
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".photo-")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="ascii") as fh:
            fh.write(token)
        os.replace(tmp, _path(user_id))
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def read_photo(user_id: int) -> bytes | None:
    try:
        raw = crypto.decrypt_blob(_path(user_id).read_text(encoding="ascii"))
    except OSError:
        return None
    return base64.b64decode(raw) if raw else None


def delete_photo(user_id: int) -> None:
    try:
        _path(user_id).unlink()
    except FileNotFoundError:
        pass


def photo_tag(user_id: int) -> str | None:
    """Changes when the stored photo changes (lets the Pi skip re-downloading)."""
    try:
        st = _path(user_id).stat()
    except OSError:
        return None
    return hashlib.sha256(f"{user_id}:{st.st_size}:{int(st.st_mtime)}".encode()).hexdigest()[:16]
