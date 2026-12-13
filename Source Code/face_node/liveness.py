"""Blink-based liveness (weak, passive anti-spoofing).

Honest scope: detects that the eyes in the live frame sequence open and close, which defeats a
static printed photo or a still image on a screen. It does NOT defeat a replayed video or a
3-D mask. Treat it as one layer; the backend still requires an enrolled face, an authorised
user and a valid schedule. If liveness cannot be established the node reports
liveness_passed=false and the backend (FACE_REQUIRE_LIVENESS=true) denies.
"""
from __future__ import annotations

import numpy as np

BLINK_DROP = 0.90     # EAR below this fraction of the open-eye baseline counts as closed
RECOVER = 0.88        # and must come back above this fraction
MIN_FRAMES = 6
MAX_CENTER_SHIFT = 0.35   # fraction of face width the face may move: guards against swapping faces mid-check


def eye_aspect_ratio(pts: np.ndarray) -> float:
    """pts: (6,2) landmarks p1..p6 of one eye (dlib 68-point order)."""
    a = np.linalg.norm(pts[1] - pts[5])
    b = np.linalg.norm(pts[2] - pts[4])
    c = np.linalg.norm(pts[0] - pts[3]) or 1.0
    return float((a + b) / (2.0 * c))


def ear_from_68(points68: np.ndarray) -> float:
    return (eye_aspect_ratio(points68[36:42]) + eye_aspect_ratio(points68[42:48])) / 2.0


def detect_blink(ears) -> bool:
    ears = [e for e in ears if e is not None]
    if len(ears) < MIN_FRAMES:
        return False
    arr = np.array(ears)
    baseline = float(np.median(np.sort(arr)[len(arr) // 2:]))   # median of the open-eye half
    if baseline < 0.15:                                          # eyes never open (or bad landmarks)
        return False
    closed = arr < BLINK_DROP * baseline
    if not closed.any() or closed.all():
        return False
    i = int(np.argmax(closed))
    return bool((arr[i:] > RECOVER * baseline).any())            # closed, then reopened


def same_person_position(centers, widths) -> bool:
    if not centers:
        return False
    c = np.array(centers, dtype=float)
    w = float(np.median(widths)) or 1.0
    return bool(np.max(np.linalg.norm(c - np.median(c, axis=0), axis=1)) <= MAX_CENTER_SHIFT * w)


class BlinkLiveness:
    """Feed frames with `add(frame)`; query `passed()`. Uses the shared dlib models."""

    def __init__(self, core):
        self.core = core
        self.ears, self.centers, self.widths = [], [], []
        self._rect, self._n = None, 0

    DETECT_EVERY = 10    # face detection is the slow part: re-detect every 4th frame, reuse the box in between
                         # (landmarks on a known box are fast), so a 150-300 ms blink is sampled several times

    def add(self, frame_rgb) -> None:
        self._n += 1
        if self._rect is not None and self._n % self.DETECT_EVERY != 1:
            rect = self._rect
        else:
            faces = self.core.detect_faces(frame_rgb)
            if len(faces) != 1:
                self._rect = None
                self.ears.append(None)
                return
            rect, _ = faces[0]
            self._rect = rect
        shape = self.core._load()["shape68"](frame_rgb, rect)
        pts = np.array([(p.x, p.y) for p in shape.parts()], dtype=float)
        self.ears.append(ear_from_68(pts))
        self.centers.append(((rect.left() + rect.right()) / 2, (rect.top() + rect.bottom()) / 2))
        self.widths.append(rect.width())

    def summary(self) -> str:
        e = [x for x in self.ears if x is not None]
        if not e:
            return f"frames={len(self.ears)} no usable face frames"
        return f"frames={len(self.ears)} usable={len(e)} ear min={min(e):.2f} max={max(e):.2f}"

    def passed(self) -> bool:
        return detect_blink(self.ears) and same_person_position(self.centers, self.widths)
