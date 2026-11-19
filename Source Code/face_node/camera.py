"""Frame sources. All return RGB uint8 numpy arrays; failures raise CameraError (node reports camera_error)."""
from __future__ import annotations

import numpy as np


class CameraError(Exception):
    pass


class OpenCVCamera:
    def __init__(self, index=0, width=1280, height=720):
        import cv2
        self._cv2 = cv2
        self._cap = cv2.VideoCapture(index)
        if not self._cap.isOpened():
            raise CameraError("camera could not be opened")
        self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)

    def read(self):
        ok, frame = self._cap.read()
        if not ok or frame is None:
            raise CameraError("camera returned no frame")
        return self._cv2.cvtColor(frame, self._cv2.COLOR_BGR2RGB)

    def close(self):
        self._cap.release()


class Picamera2Camera:
    def __init__(self, width=1280, height=720):
        try:
            from picamera2 import Picamera2
            self._cam = Picamera2()
            self._cam.configure(self._cam.create_video_configuration(main={"size": (width, height), "format": "RGB888"}))
            self._cam.start()
        except Exception as exc:
            raise CameraError(f"picamera2 failed: {type(exc).__name__}")

    def read(self):
        try:
            return np.ascontiguousarray(self._cam.capture_array("main")[:, :, :3])
        except Exception as exc:
            raise CameraError(f"capture failed: {type(exc).__name__}")

    def close(self):
        try:
            self._cam.stop(); self._cam.close()
        except Exception:
            pass


class FileCamera:
    """Replays one image (bench tests / dry runs). Not for production."""

    def __init__(self, path):
        from PIL import Image
        try:
            self._img = np.asarray(Image.open(path).convert("RGB"), dtype=np.uint8)
        except Exception:
            raise CameraError("cannot read the test image")

    def read(self):
        return self._img.copy()

    def close(self):
        pass


def make_camera(cfg):
    if cfg.camera == "picamera2":
        return Picamera2Camera()
    if cfg.camera == "file":
        return FileCamera(cfg.camera_file)
    return OpenCVCamera(cfg.camera_index)
