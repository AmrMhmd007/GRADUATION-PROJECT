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
import os
import signal
import sys
import threading
import time
from dataclasses import dataclass

import aiu_face_core as core
from backend_client import BackendClient, BackendError
from camera import CameraError, make_camera
from liveness import BlinkLiveness
from monitor import LatestFrameCamera, Monitor
from lock import make_lock
from node_config import ConfigError, load_config
from profile_store import ProfileStore
from template_store import TemplateStore

log = logging.getLogger("aiu.node")
PROC_WIDTH = 640           # frames are downscaled so HOG detection stays fast on a Pi 4
MAX_HOLD_SECONDS = 6 * 3600   # a lecture hold never lasts longer than this (matches the backend cap)
MIN_FACE_WIDTH = int(os.environ.get("AIU_MIN_FACE_WIDTH", "50"))   # px at PROC_WIDTH; further away than this is not an access attempt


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
    def __init__(self, cfg, camera, lock, client, core_mod=core, liveness_factory=None, sleep=time.sleep, clock=time.monotonic, store=None, profiles=None, monitor=None, room=None, room_runner=None):
        self.monitor = monitor
        self.room_runner = room_runner
        self.room = room                  # optional room.RoomController (LED/sensor scenario)
        self.armed = True                 # until the backend says otherwise (never locks people out on its own)
        self.cfg, self.camera, self.lock, self.client = cfg, camera, lock, client
        self.store = store
        self.profiles = profiles
        self.core = core_mod
        self.liveness_factory = liveness_factory or (lambda: BlinkLiveness(core_mod))
        self.sleep, self.clock = sleep, clock

    # ---- one access attempt ------------------------------------------------------------
    def attempt(self) -> Outcome:
        cfg = self.cfg
        frames = []
        if self.room is not None:
            self.room.on_face(cfg.liveness_window_seconds + 4.0)      # red blinks for the whole attempt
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
                if live and len(frames) >= 8 and live.passed():
                    break          # blink seen: do not keep the person waiting for the rest of the window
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
        if live and not liveness_passed:
            log.info("liveness not passed: %s", live.summary() if hasattr(live, "summary") else "")

        # Local recognition: who does this look like? Only a HINT sent along with the embedding; if the
        # cache is empty/stale/unsure we send no claim and the backend identifies the face itself.
        claimed = None
        if self.store is not None:
            hit = self.store.identify(best.embedding, self.core.MODEL_VERSION)
            if hit:
                claimed = hit[0]
                log.info("local match: %s (user %s)", hit[1], hit[0])      # name + id only, never the vector
        try:
            reply = self.client.verify(embedding=best.embedding, quality=best.quality,
                                       liveness_passed=liveness_passed, model_version=self.core.MODEL_VERSION,
                                       claimed_user_id=claimed)
        except BackendError as exc:
            log.error("verify failed: %s", exc)
            return Outcome("backend_error", str(exc))
        finally:
            best = None  # drop the embedding reference promptly; it is never written anywhere

        decision = reply["decision"]
        if self.room is not None and decision in ("DENY", "GRANT"):
            if decision == "GRANT":
                self.room.on_grant(self.clock())
            else:
                self.room.on_denied()
        if decision == "ATTENDANCE":
            # A student was recognised for a lecture that is already open: attendance recorded, nothing to unlock.
            return Outcome("attendance", reply.get("reason", ""))
        if decision != "GRANT":
            if not liveness_passed and decision == "DENY":
                return Outcome("liveness_failed", reply.get("reason", ""))
            return Outcome("denied" if decision == "DENY" else "unavailable", reply.get("reason", ""))

        hold = reply.get("hold_seconds")
        if hold and hold > 0:
            # The lecturer started a lecture: keep the door open until it ends (capped), without blocking recognition.
            unlocked = self.lock.open_for(min(float(hold), MAX_HOLD_SECONDS))
            self._note("granted", f"Lecture started: door held open for {int(min(hold, MAX_HOLD_SECONDS)) // 60} min")
        else:
            unlocked = self.lock.open_for(cfg.unlock_seconds)   # returns at once; the relay closes on a timer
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
        seen = bool(faces) and faces[0][0].width() >= MIN_FACE_WIDTH
        if seen != getattr(self, "_seen_prev", False):
            self._seen_prev = seen
            log.info("camera: %s", "face in front of the door" if seen else "nobody in front of the door")
        if seen and self.room is not None:
            self.room.on_face(4.0)
        return seen

    def sync_templates(self) -> bool:
        """Refresh the local template cache. Failures keep the old cache (the backend is the authority anyway)."""
        if self.store is None:
            return False
        try:
            snap = self.client.fetch_templates(self.store.etag)
            changed = self.store.update_from_backend(snap)
            if changed and self.profiles is not None:
                st = self.profiles.sync(snap.get("profiles", []), self.client.fetch_photo)
                log.info("profiles: %s", st)
            return changed
        except (BackendError, ValueError, OSError) as exc:
            log.warning("template sync failed (%s); keeping cached templates", exc)
            return False

    def _sync_loop(self, stop: threading.Event):
        while not stop.is_set():
            if self.sync_templates():
                log.info("template cache updated: %d people", len(self.store))
            stop.wait(self.cfg.sync_seconds)

    def refresh_schedule(self) -> None:
        got = self.client.schedule()
        if got is None:
            return                                   # backend unreachable: keep the last known state
        armed, reason = got
        if armed != self.armed:
            log.info("timetable slot %s (%s)", "ACTIVE" if armed else "not active", reason)
            self._note("armed" if armed else "idle", reason)
        self.armed = armed

    def _schedule_loop(self, stop: threading.Event):
        while not stop.is_set():
            try:
                self.refresh_schedule()
            except Exception as exc:
                log.warning("schedule refresh failed: %s", type(exc).__name__)
            stop.wait(10)

    def _admin_unlock(self):
        """An admin approved a door request from the dashboard: one normal unlock, nothing else changes."""
        # The relay is held for the whole period, so run it off the monitor thread (heartbeats must keep flowing).
        def _open():
            ok = self.lock.unlock(self.cfg.admin_unlock_seconds)
            log.info("admin approved entry: door %s", "unlocked" if ok else "NOT unlocked (lock error)")
            self._note("granted", "Admin approved the entry" if ok else "Admin approved but the lock did not respond")
            if not ok:
                try:
                    self.client.lock_rejected()
                except Exception as exc:
                    log.warning("could not report the rejected command: %s", type(exc).__name__)
        threading.Thread(target=_open, daemon=True, name="admin-unlock").start()

    def _admin_lock(self):
        """Admin pressed Lock on the dashboard: de-energise the relay now (a lecture hold is cancelled)."""
        secure = getattr(self.lock, "secure", None)
        if secure:
            secure()
        log.info("admin locked the door")
        self._note("admin_unlock", "Admin locked the door")

    def _note(self, kind, text=""):
        if self.monitor is not None:
            self.monitor.event(kind, text)

    def run(self, stop: threading.Event):
        threading.Thread(target=self._schedule_loop, args=(stop,), daemon=True, name="schedule").start()
        if self.monitor is not None:
            self.monitor.on_unlock = self._admin_unlock
            self.monitor.on_lock = self._admin_lock
            self.monitor.lock_state_fn = lambda: (not self.lock.is_open) if getattr(self.lock, "name", "") == "gpio" else None
            self._note("node_started", "Door node started")
            threading.Thread(target=self.monitor.run, args=(stop,), daemon=True, name="monitor").start()
        if self.room_runner is not None:
            threading.Thread(target=self.room_runner.run, args=(stop,), daemon=True, name="room").start()
        if self.store is not None:
            threading.Thread(target=self._sync_loop, args=(stop,), daemon=True, name="template-sync").start()
        consecutive = 0
        camera_failures = 0
        while not stop.is_set():
            try:
                consecutive = consecutive + 1 if self.face_present() else 0
                if consecutive == 1 and self.monitor is not None:
                    self.monitor.face_detected()
                camera_failures = 0
            except CameraError as exc:
                camera_failures += 1
                if camera_failures in (1, 10, 100):
                    log.error("camera unavailable (%s); door stays locked", exc)
                    self.client.report_node_fault("camera_error")
                stop.wait(min(30, 2 * camera_failures))
                continue
            if consecutive >= 2:
                out = self.attempt()
                log.info("attempt result=%s %s", out.result, out.detail)   # no embedding / image in logs
                self._note("granted" if out.result == "granted" else ("camera_error" if out.result == "camera_error" else "attempt"),
                           f"{out.result}: {out.detail}"[:160])
                consecutive = 0
                stop.wait(self.cfg.cooldown_seconds)
            else:
                stop.wait(0.2)


def make_room(cfg, lock, client, note_fn=None):
    """Room module (LEDs, PIR/sound sensors, auto-secure). AIU_ROOM=off (default) -> nothing changes."""
    if cfg.room_driver == "off":
        return None, None
    import room as room_mod
    rcfg = room_mod.RoomCfg(grant_show=max(4.0, cfg.unlock_seconds + 1.0), check_every=cfg.room_check_every, empty_after=cfg.room_empty_after, warn=cfg.room_warn)
    if cfg.room_driver == "gpio":
        pins = room_mod.RoomPins(pir=cfg.room_pir_pins, sound=cfg.room_sound_pins, red=cfg.room_led_pins[0],
                                 green=cfg.room_led_pins[1], yellow=cfg.room_led_pins[2], buzzer=cfg.room_buzzer_pin,
                                 sound_active_high=cfg.room_sound_active_high)
        io = room_mod.GpioRoomIO(pins, rcfg)
    else:
        io = room_mod.DryRunRoomIO()
    ctrl = room_mod.RoomController(rcfg)
    return ctrl, room_mod.RoomRunner(ctrl, io, lock, client, lambda: getattr(client, "session_open", False), note_fn=note_fn)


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
    camera, lock = LatestFrameCamera(make_camera(cfg)), make_lock(cfg)
    client = BackendClient(cfg)
    monitor = Monitor(cfg, client, camera)
    lock.on_state = client.lock_state
    room, runner = make_room(cfg, lock, client, note_fn=monitor.event)
    log.info("room module: %s (LED pins R/G/Y=%s, PIR=%s, sound=%s, buzzer=%s); lock relay pin %s",
             cfg.room_driver, cfg.room_led_pins, cfg.room_pir_pins, cfg.room_sound_pins, cfg.room_buzzer_pin, cfg.lock_gpio_pin)
    try:
        FaceDoorNode(cfg, camera, lock, client, store=TemplateStore(cfg.template_cache, cfg.node_key),
                     profiles=ProfileStore(cfg.profile_dir, cfg.node_key), monitor=monitor,
                     room=room, room_runner=runner).run(stop)
    finally:
        camera.close()
        getattr(lock, "close", lambda: None)()
    return 0


if __name__ == "__main__":
    sys.exit(main())
