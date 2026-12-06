"""Per-person profile folders on the Pi, created automatically from the backend's profile list:

    <profile_dir>/<user name>/profile.json   name, role, user_id, enrolled, photo_tag
    <profile_dir>/<user name>/photo.enc      the ONE enrollment photo, Fernet-encrypted (only when the backend has one)

A folder appears as soon as the staff account exists (enrolled=false) and disappears when the account is
deactivated/removed; the photo is deleted when the Face ID is revoked. Door-time images are never saved.
The folder name is the person's name from the software. It comes from the backend, so it is validated (no path separators, no leading dot, no control characters) before it is ever used as a path, and only folders that contain our own profile.json are ever removed.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile

from template_store import _fernet

_BAD = re.compile(r"[\x00-\x1f/\\]")


def valid_folder(name) -> bool:
    return isinstance(name, str) and 0 < len(name) <= 60 and not name.startswith(".") and not _BAD.search(name) and name.strip() == name


def _atomic_write(path: str, data: bytes) -> None:
    d = os.path.dirname(path)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp-")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


class ProfileStore:
    def __init__(self, root: str, node_key: str):
        self.root = root
        self._f = _fernet(node_key)

    def _dir(self, code: str) -> str:
        if not valid_folder(code):
            raise ValueError("invalid profile folder")
        return os.path.join(self.root, code)

    def _read_json(self, code: str):
        try:
            with open(os.path.join(self._dir(code), "profile.json"), "r", encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return {}

    def sync(self, profiles: list, fetch_photo) -> dict:
        """Make the folders match `profiles`. fetch_photo(user_id) -> bytes (raises on failure). Returns counters."""
        os.makedirs(self.root, mode=0o700, exist_ok=True)
        wanted, stats = set(), {"created": 0, "updated": 0, "removed": 0, "photos": 0}
        for p in profiles:
            code = p.get("folder")
            if not valid_folder(code) or code in wanted:
                continue                      # ignore anything that is not a safe, unique folder name
            wanted.add(code)
            d = self._dir(code)
            old = self._read_json(code)
            if old.get("user_id") != p.get("user_id"):
                old = {}                      # the folder belonged to someone else (rename): start clean
            if not os.path.isdir(d):
                os.makedirs(d, mode=0o700)
                stats["created"] += 1
            meta = {"user_id": int(p["user_id"]), "name": str(p.get("name", "")), "role": str(p.get("role", "")),
                    "enrolled": bool(p.get("enrolled")), "photo_tag": p.get("photo_tag")}
            photo_path = os.path.join(d, "photo.enc")
            tag = meta["photo_tag"]
            if meta["enrolled"] and tag:
                if old.get("photo_tag") != tag or not os.path.exists(photo_path):
                    try:
                        _atomic_write(photo_path, self._f.encrypt(fetch_photo(meta["user_id"])))
                        stats["photos"] += 1
                    except Exception:
                        meta["photo_tag"] = None          # retry on the next sync
            elif os.path.exists(photo_path):
                os.unlink(photo_path)                      # revoked / no photo any more
            if old != meta:
                _atomic_write(os.path.join(d, "profile.json"), json.dumps(meta, indent=2).encode())
                if old:
                    stats["updated"] += 1
        for name in os.listdir(self.root):                 # drop folders of people who are gone (ours only)
            d = os.path.join(self.root, name)
            if name not in wanted and os.path.isdir(d) and not os.path.islink(d) and self._is_ours(d):
                shutil.rmtree(d)
                stats["removed"] += 1
        return stats

    @staticmethod
    def _is_ours(d: str) -> bool:
        try:
            with open(os.path.join(d, "profile.json"), "r", encoding="utf-8") as fh:
                return isinstance(json.load(fh).get("user_id"), int)
        except (OSError, ValueError, AttributeError):
            return False

    def read_photo(self, code: str):
        try:
            with open(os.path.join(self._dir(code), "photo.enc"), "rb") as fh:
                return self._f.decrypt(fh.read())
        except (OSError, ValueError, Exception):
            return None
