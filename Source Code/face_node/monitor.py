"""Live monitor link to the backend (admin Door Monitor). Sends status events, and camera frames ONLY while the
backend says an admin is watching. Frames come from the node's own latest camera frame (no second camera
access), are resized/compressed in memory, sent over the same authenticated connection, and never stored.
Local kill switch: AIU_LIVE_VIEW=off (then nothing but status events is ever sent)."""
from __future__ import annotations

import collections
import io
import logging
import threading
import time

log = logging.getLogger("aiu.monitor")
FRAME_WIDTH = 640
FRAME_INTERVAL = 0.4        # ~2.5 fps while watched
IDLE_INTERVAL = 1.0


class LatestFrameCamera:
    """Wraps the real camera; remembers the newest frame so the monitor never touches the hardware itself."""

    def __init__(self, camera):
        self._cam = camera
        self._lock = threading.Lock()
        self._last = None

    def read(self):
        f = self._cam.read()
        with self._lock:
            self._last = f
        return f

    def latest(self):
        with self._lock:
            return self._last

    def close(self):
        self._cam.close()


def encode_jpeg(frame, width=FRAME_WIDTH, quality=60) -> bytes:
    from PIL import Image
    im = Image.fromarray(frame)
    if im.width > width:
        im = im.resize((width, int(im.height * width / im.width)))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=quality)
    return buf.getvalue()


class Monitor:
    def __init__(self, cfg, client, camera, clock=time.monotonic):
        self.cfg, self.client, self.camera, self.clock = cfg, client, camera, clock
        self.enabled = bool(getattr(cfg, "live_view", True))
        self._events = collections.deque(maxlen=20)
        self._lock = threading.Lock()
        self._last_face = -1e9
        self.lock_state_fn = None         # set by the node: () -> True/False/None (real relay state, None = unknown)
        self.on_lock = None               # set by the node: admin pressed Lock on the dashboard
        self.on_unlock = None             # set by the node: called ONCE when an admin approves an entry

    def event(self, kind: str, text: str = "") -> None:
        with self._lock:
            self._events.append({"kind": kind, "text": text[:160]})

    def face_detected(self) -> None:
        now = self.clock()
        if now - self._last_face > 8:
            self._last_face = now
            self.event("face_detected", "A face is in front of the camera")

    def _drain(self):
        with self._lock:
            ev = list(self._events)
            self._events.clear()
        return ev

    def step(self) -> bool:
        """One cycle. Returns True when frames are being streamed (so the caller polls faster)."""
        ev = self._drain()
        locked = self.lock_state_fn() if self.lock_state_fn else None
        got = self.client.monitor(ev) if locked is None else self.client.monitor(ev, locked=locked)
        stream, unlock, lock = (tuple(got) + (False,))[:3] if got is not None else (None, False, False)
        if lock and self.on_lock is not None:
            self.on_lock()
        if unlock and self.on_unlock is not None:
            self.on_unlock()
        if stream is None:                       # backend unreachable: keep events for the next cycle
            with self._lock:
                self._events.extendleft(reversed(ev))
            return False
        if stream and self.enabled:
            f = self.camera.latest() if hasattr(self.camera, "latest") else None
            if f is not None:
                self.client.send_frame(encode_jpeg(f))
            return True
        return False

    def run(self, stop: threading.Event) -> None:
        while not stop.is_set():
            try:
                busy = self.step()
            except Exception as exc:               # monitoring must never disturb the door logic
                log.warning("monitor step failed: %s", type(exc).__name__)
                busy = False
            stop.wait(FRAME_INTERVAL if busy else IDLE_INTERVAL)
