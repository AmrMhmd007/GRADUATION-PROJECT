"""Local cache of enrolled face templates on the Pi, synced from the backend.

Purpose: let the Pi recognise WHO is at the door locally (fast, works for logging/UX) and send the
person's id with the embedding. It is NOT an authority: the backend re-verifies every attempt, so a
stale, tampered or stolen cache can never open a door by itself.

At rest the cache is encrypted (Fernet, key derived from the node key) and written 0600 with an atomic
rename. That only protects a copied file; enable full-disk encryption on the Pi for real protection.
Embeddings are never logged.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import tempfile
import threading

import numpy as np


def _fernet(node_key: str):
    from cryptography.fernet import Fernet
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"aiu-face-templates-v1|" + node_key.encode()).digest()))


class TemplateStore:
    def __init__(self, path: str, node_key: str):
        self.path, self._f = path, _fernet(node_key)
        self._lock = threading.Lock()
        self.etag = None
        self.model_version = None
        self.match_threshold = 1.0           # until synced, nothing matches
        self.ambiguity_margin = 1.0
        self._ids, self._names, self._mat = [], [], np.zeros((0, 0))
        self.load()

    # ---- persistence ---------------------------------------------------------------------
    def load(self) -> bool:
        try:
            with open(self.path, "rb") as fh:
                data = json.loads(self._f.decrypt(fh.read()))
        except Exception:
            return False                     # missing / corrupt / wrong key: start empty, fail closed
        self._apply(data)
        return True

    def save(self, data: dict) -> None:
        d = os.path.dirname(self.path) or "."
        os.makedirs(d, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=d, prefix=".tpl-")
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "wb") as fh:
                fh.write(self._f.encrypt(json.dumps(data).encode()))
            os.replace(tmp, self.path)
        except Exception:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def _apply(self, data: dict) -> None:
        tpls = data.get("templates", [])
        with self._lock:
            self.etag = data.get("etag")
            self.model_version = data.get("model_version")
            self.match_threshold = float(data.get("match_threshold", 1.0))
            self.ambiguity_margin = float(data.get("ambiguity_margin", 1.0))
            self._ids = [int(t["user_id"]) for t in tpls]
            self._names = [str(t["name"]) for t in tpls]
            self._mat = np.array([t["embedding"] for t in tpls], dtype=np.float64) if tpls else np.zeros((0, 0))

    def update_from_backend(self, snapshot: dict) -> bool:
        """Apply a /node/templates reply. Returns True if the cache changed."""
        if snapshot.get("unchanged"):
            return False
        if not isinstance(snapshot.get("templates"), list) or "etag" not in snapshot:
            raise ValueError("malformed template snapshot")
        self.save(snapshot)
        self._apply(snapshot)
        return True

    # ---- local matching (same rules as the backend; thresholds come from the backend) -------
    def __len__(self):
        return len(self._ids)

    def identify(self, probe, model_version: str):
        """Returns (user_id, name, score) or None. Ambiguous or below-threshold => None."""
        with self._lock:
            if len(self._ids) == 0 or model_version != self.model_version:
                return None
            scores = self._mat @ np.asarray(probe, dtype=np.float64)
            order = np.argsort(-scores)
            best = int(order[0])
            if scores[best] < self.match_threshold:
                return None
            for j in order[1:]:
                if self._ids[int(j)] != self._ids[best] and scores[best] - scores[int(j)] < self.ambiguity_margin:
                    return None
                if scores[best] - scores[int(j)] >= self.ambiguity_margin:
                    break
            return self._ids[best], self._names[best], float(scores[best])
