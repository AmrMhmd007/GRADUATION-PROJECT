#!/usr/bin/env python3
"""AIU Smart Campus - Raspberry Pi face door node.

Local work (on the Pi): camera -> face detection -> blink liveness -> embedding. Nothing else.
The BACKEND is the only authority: it matches the embedding against enrolled templates, checks
the account, door assignment, schedule and overrides, and answers GRANT / DENY / UNAVAILABLE.
This node unlocks ONLY on an explicit, well-formed GRANT, then reports whether the relay was
actually driven. Images and embeddings are never stored or logged; only the embedding vector
and metadata are sent (no image, no video).

Fail-closed rules: timeout, network error, bad reply, camera failure, low quality, multiple
faces, failed/unsupported liveness, or anything not exactly GRANT => the door stays locked.
"""
from __future__ import annotations

import logging
import signal
import sys
import threading
import time
from dataclasses import dataclass

import aiu_face_core as core
from backend_client import BackendClient, BackendError
from camera import CameraError, make_camera
from liveness import BlinkLiveness
from lock import make_lock
from node_config import ConfigError, load_config

log = logging.getLogger("aiu.node")
PROC_WIDTH = 640           # frames are downscaled so HOG detection stays fast on a Pi 4
MIN_FACE_WIDTH = 90        # px at PROC_WIDTH; further away than this is not an access attempt


@dataclass
class Outcome:
    result: str            # granted | denied | unavailable | camera_error | no_face | multiple_faces |
                           # low_quality | liveness_failed | backend_error
    detail: str = ""
    unlocked: bool = False


def downscale(frame):
    h, w = frame.shape[:2]
    if w <= PROC_WIDTH:
        return frame
    from PIL import Image
    import numpy as np
    return np.asarray(Image.fromarray(frame).resize((PROC_WIDTH, int(h * PROC_WIDTH / w))), dtype="uint8")


class FaceDoorNode:
    def __init__(self, cfg, camera, lock, client, core_mod=core, liveness_factory=None, sleep=time.sleep, clock=time.monotonic):
        self.cfg, self.camera, self.lock, self.client = cfg, camera, lock, client
        self.core = core_mod
        self.liveness_factory = liveness_factory or (lambda: BlinkLiveness(core_mod))
        self.sleep, self.clock = sleep, clock

    # ---- one access attempt ------------------------------------------------------------
    def attempt(self) -> Outcome:
        cfg = self.cfg
        frames = []
        live = self.liveness_factory() if cfg.liveness_mode == "blink" else None
        end = self.clock() + (cfg.liveness_window_seconds if live else 0.3)
        try:
            while True:
                f = downscale(self.camera.read())
                frames.append(f)
                if live:
                    live.add(f)
                if self.clock() >= end:
                    break
                self.sleep(0.05)
        except CameraError as exc:
            log.error("camera failure: %s", exc)
            self.client.report_node_fault("camera_error")
            return Outcome("camera_error", str(exc))

        # Pick the sharpest/best frame that has exactly one usable face.
        best = None
        multiple = False
        for f in frames[-6:]:
            try:
                a = self.core.analyze_single_face(f, jitters=1)
            except self.core.FaceCoreError as exc:
                multiple = multiple or exc.code == "multiple_faces"
                continue
            if best is None or a.quality > best.quality:
                best = a
        if best is None:
            return Outcome("multiple_faces" if multiple else "no_face")
        if best.details.get("face_width_px", 0) < MIN_FACE_WIDTH:
            return Outcome("no_face", "too far from the camera")
        if best.quality < cfg.min_quality:
            return Outcome("low_quality", f"quality {best.quality:.2f}")

        # Honest liveness: only ever claim True when a blink was actually observed.
        liveness_passed = bool(live.passed()) if live else False

        try:
            reply = self.client.verify(embedding=best.embedding, quality=best.quality,
                                       liveness_passed=liveness_passed, model_version=self.core.MODEL_VERSION)
        except BackendError as exc:
            log.error("verify failed: %s", exc)
            return Outcome("backend_error", str(exc))
        finally:
            best = None  # drop the embedding reference promptly; it is never written anywhere

        decision = reply["decision"]
        if decision != "GRANT":
            if not liveness_passed and decision == "DENY":
                return Outcome("liveness_failed", reply.get("reason", ""))
            return Outcome("denied" if decision == "DENY" else "unavailable", reply.get("reason", ""))

        unlocked = self.lock.unlock(cfg.unlock_seconds)
        acked = self.client.ack(reply["event_id"], unlocked)
        if not acked:
            log.warning("ack for event %s could not be delivered", reply["event_id"])
        return Outcome("granted", "", unlocked)

    # ---- presence loop -----------------------------------------------------------------
    def face_present(self) -> bool:
        try:
            f = downscale(self.camera.read())
        except CameraError:
            raise
        faces = self.core.detect_faces(f)
        return bool(faces) and faces[0][0].width() >= MIN_FACE_WIDTH

    def run(self, stop: threading.Event):
        consecutive = 0
        camera_failures = 0
        while not stop.is_set():
            try:
                consecutive = consecutive + 1 if self.face_present() else 0
                camera_failures = 0
            except CameraError as exc:
                camera_failures += 1
                if camera_failures in (1, 10, 100):
                    log.error("camera unavailable (%s); door stays locked", exc)
                    self.client.report_node_fault("camera_error")
                stop.wait(min(30, 2 * camera_failures))
                continue
            if consecutive >= 3:
                out = self.attempt()
                log.info("attempt result=%s %s", out.result, out.detail)   # no embedding / image in logs
                consecutive = 0
                stop.wait(self.cfg.cooldown_seconds)
            else:
                stop.wait(0.2)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        cfg = load_config()
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2
    if not core.engine_available():
        print("Face models are not installed (pip install -r requirements.txt).", file=sys.stderr)
        return 3
    log.info("starting %r camera=%s liveness=%s lock=%s", cfg, cfg.camera, cfg.liveness_mode, cfg.lock_driver)
    if cfg.liveness_mode == "none":
        log.warning("AIU_LIVENESS_MODE=none: liveness_passed will always be false; the backend will deny while FACE_REQUIRE_LIVENESS=true")
    if cfg.lock_driver == "dryrun":
        log.warning("AIU_LOCK_DRIVER=dryrun: the door will NOT be driven")
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    camera, lock = make_camera(cfg), make_lock(cfg)
    try:
        FaceDoorNode(cfg, camera, lock, BackendClient(cfg)).run(stop)
    finally:
        camera.close()
        getattr(lock, "close", lambda: None)()
    return 0


if __name__ == "__main__":
    sys.exit(main())
