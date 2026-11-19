"""AIU Face ID core: detection, quality scoring and embedding extraction.

THE SAME FILE runs in two places so that enrollment (backend) and door
recognition (Raspberry Pi) produce compatible embeddings:

  * Source Code/face_node/aiu_face_core.py                (canonical copy)
  * Source Code/backend/app/services/aiu_face_core.py     (byte-identical copy)

A test (backend/tests/test_face_core_sync.py) fails if the two copies differ.
Never edit one without the other (`python face_node/sync_core.py` copies it).

Model: dlib ResNet face recognition model v1 (128-d) + dlib HOG frontal
detector + dlib 5-point landmark aligner, all from the `dlib-bin` and
`face-recognition-models` PyPI packages. Embeddings are L2-normalised.
Changing any of this MUST change MODEL_VERSION so old templates are never
compared against incompatible vectors.
"""
from __future__ import annotations

import math
import threading
from dataclasses import dataclass, field

try:  # optional dependency: the backend must still start without the face packages
    import numpy as np
except ImportError:  # pragma: no cover
    np = None

MODEL_VERSION = "dlib-resnet-v1-128d"
EMBEDDING_DIM = 128

# Detection: HOG detector scores; real faces typically >1.0, false positives <0.3.
DETECT_UPSAMPLE = 1
DETECT_MIN_SCORE = 0.8
# A second face counts as "another person in frame" if its box is at least this
# fraction of the largest face's area.
SECOND_FACE_AREA_RATIO = 0.25

_lock = threading.Lock()
_models = {}


class FaceCoreError(Exception):
    """Capture problem with a stable machine-readable `code` and a user-safe message."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class FaceAnalysis:
    embedding: list            # L2-normalised, EMBEDDING_DIM floats
    quality: float             # 0..1, min of the sub-scores below
    details: dict = field(default_factory=dict)   # non-biometric diagnostics only
    detection_score: float = 0.0
    face_count: int = 1


def _model_dir():
    """Locate the weights shipped by the `face-recognition-models` wheel WITHOUT importing that
    package: its __init__ imports pkg_resources, which current setuptools no longer provides."""
    import importlib.util
    import os
    spec = importlib.util.find_spec("face_recognition_models")
    if spec is None or not spec.submodule_search_locations:
        raise ImportError("face_recognition_models is not installed")
    return os.path.join(list(spec.submodule_search_locations)[0], "models")


def _load():
    with _lock:
        if _models:
            return _models
        import os
        import dlib  # imported lazily: the module can be imported without dlib installed
        d = _model_dir()
        _models["dlib"] = dlib
        _models["detector"] = dlib.get_frontal_face_detector()
        _models["shape5"] = dlib.shape_predictor(os.path.join(d, "shape_predictor_5_face_landmarks.dat"))
        _models["shape68"] = dlib.shape_predictor(os.path.join(d, "shape_predictor_68_face_landmarks.dat"))
        _models["rec"] = dlib.face_recognition_model_v1(os.path.join(d, "dlib_face_recognition_resnet_model_v1.dat"))
        return _models


def engine_available() -> bool:
    if np is None:
        return False
    try:
        _load()
        return True
    except Exception:
        return False


def _clamp01(x: float) -> float:
    return 0.0 if x < 0 else 1.0 if x > 1 else float(x)


def _lap_var(gray: np.ndarray) -> float:
    g = gray.astype(np.float32)
    lap = -4 * g[1:-1, 1:-1] + g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:]
    return float(lap.var())


def _resize_gray(crop_rgb: np.ndarray, size: int = 112) -> np.ndarray:
    from PIL import Image
    return np.asarray(Image.fromarray(crop_rgb).convert("L").resize((size, size)), dtype=np.uint8)


def normalise(vec) -> list:
    v = np.asarray(vec, dtype=np.float64)
    n = float(np.linalg.norm(v))
    if not math.isfinite(n) or n == 0:
        raise FaceCoreError("invalid_embedding", "Could not compute a valid face template")
    return (v / n).tolist()


def detect_faces(img_rgb: np.ndarray, min_score: float = DETECT_MIN_SCORE, upsample: int = DETECT_UPSAMPLE):
    """Returns [(rect, score)] sorted by area (largest first), score >= min_score."""
    m = _load()
    rects, scores, _ = m["detector"].run(img_rgb, upsample, 0.0)
    out = [(r, float(s)) for r, s in zip(rects, scores) if s >= min_score]
    out.sort(key=lambda t: -(t[0].width() * t[0].height()))
    return out


def quality_metrics(img_rgb: np.ndarray, rect, shape5) -> dict:
    h, w = img_rgb.shape[:2]
    top, bottom = max(rect.top(), 0), min(rect.bottom(), h)
    left, right = max(rect.left(), 0), min(rect.right(), w)
    crop = img_rgb[top:bottom, left:right]
    if crop.size == 0:
        raise FaceCoreError("no_face", "No face found")
    gray = _resize_gray(crop)
    pts = np.array([(p.x, p.y) for p in shape5.parts()], dtype=float)
    a, b = pts[0:2].mean(0), pts[2:4].mean(0)
    reye, leye = (a, b) if a[0] <= b[0] else (b, a)
    eye_dist = float(np.linalg.norm(leye - reye)) or 1.0
    mid = (reye + leye) / 2
    yaw = abs(float(pts[4][0] - mid[0])) / eye_dist
    roll = abs(math.degrees(math.atan2(leye[1] - reye[1], leye[0] - reye[0])))
    face_w = rect.width()
    lap = _lap_var(gray)
    mean, std = float(gray.mean()), float(gray.std())
    scores = {
        "size": _clamp01((face_w - 60) / 60.0),                       # <60px useless, >=120px full
        "sharpness": _clamp01((lap - 25.0) / 95.0),
        "brightness": _clamp01(min((mean - 30.0) / 40.0, (230.0 - mean) / 40.0)),
        "contrast": _clamp01((std - 10.0) / 15.0),
        "pose": _clamp01(min(1.0 - (yaw - 0.12) / 0.28, 1.0 - (roll - 10.0) / 15.0)),
    }
    return {"face_width_px": int(face_w), "scores": {k: round(v, 3) for k, v in scores.items()},
            "quality": round(min(scores.values()), 3)}


def embed(img_rgb: np.ndarray, rect, jitters: int = 1) -> list:
    m = _load()
    shape = m["shape5"](img_rgb, rect)
    desc = m["rec"].compute_face_descriptor(img_rgb, shape, max(1, int(jitters)))
    return normalise(np.array(desc))


def analyze_single_face(img_rgb: np.ndarray, jitters: int = 1) -> FaceAnalysis:
    """Requires exactly one clearly visible face. Raises FaceCoreError otherwise."""
    if img_rgb.ndim != 3 or img_rgb.shape[2] != 3 or img_rgb.dtype != np.uint8:
        raise FaceCoreError("invalid_image", "Unsupported image data")
    faces = detect_faces(img_rgb)
    if not faces:
        raise FaceCoreError("no_face", "No face was detected. Face the camera in good light.")
    if len(faces) > 1:
        a0 = faces[0][0].width() * faces[0][0].height()
        a1 = faces[1][0].width() * faces[1][0].height()
        if a1 >= SECOND_FACE_AREA_RATIO * a0:
            raise FaceCoreError("multiple_faces", "More than one face is visible. Only you should be in the frame.")
    rect, score = faces[0]
    m = _load()
    shape5 = m["shape5"](img_rgb, rect)
    q = quality_metrics(img_rgb, rect, shape5)
    vec = embed(img_rgb, rect, jitters=jitters)
    return FaceAnalysis(embedding=vec, quality=q["quality"], detection_score=round(score, 3),
                        details={"face_width_px": q["face_width_px"], "scores": q["scores"],
                                 "detection_score": round(score, 3)}, face_count=len(faces))

