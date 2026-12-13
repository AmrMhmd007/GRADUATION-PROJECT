"""Physical lock drivers. unlock() returns True only if the actuator was actually driven.
`dryrun` never touches hardware (default) so the whole pipeline can be rehearsed safely."""
from __future__ import annotations

import logging
import time

log = logging.getLogger("aiu.lock")


class _StateReporter:
    is_open = False          # True while the relay is energised (door physically unlocked)
    """Tells the backend when the door really locks/unlocks (on_state(locked) is set by the node). Never blocks the caller."""
    on_state = None

    def _emit(self, locked: bool) -> None:
        cb = self.on_state
        if cb is None:
            return
        import threading

        def _run():
            try:
                cb(locked)
            except Exception as exc:
                log.warning("lock state report failed: %s", type(exc).__name__)
        threading.Thread(target=_run, daemon=True, name="lock-state").start()


class DryRunLock(_StateReporter):
    name = "dryrun"

    def __init__(self):
        self.unlocks = 0

    def unlock(self, seconds: float) -> bool:
        self.unlocks += 1
        log.warning("DRY-RUN: door would unlock for %.1fs (no hardware driven)", seconds)
        return False  # honest: nothing physical happened, so the ack reports unlocked=false

    def open_for(self, seconds: float) -> bool:
        """Hold the door open for `seconds` WITHOUT blocking the caller (lecture hold)."""
        self.unlocks += 1
        log.warning("DRY-RUN: door would be held open for %.0fs (no hardware driven)", seconds)
        return False


    def secure(self) -> None:
        log.warning("DRY-RUN: door would be secured (locked) now")


class GpioRelayLock(_StateReporter):
    name = "gpio"

    def __init__(self, pin: int, active_high: bool = True, device_factory=None):
        if device_factory is None:
            from gpiozero import OutputDevice  # imported lazily: not installed off-Pi
            device_factory = OutputDevice
        self._dev = device_factory(pin, active_high=active_high, initial_value=False)
        import threading
        self._hold_lock = threading.Lock()
        self._hold_timer = None
        self._hold_end = 0.0

    def unlock(self, seconds: float) -> bool:
        try:
            self._dev.on()
            self.is_open = True
            self._emit(False)
            time.sleep(seconds)
            return True
        except Exception:
            log.exception("relay failure")
            return False
        finally:
            try:
                self._dev.off()      # always re-lock, even after errors
                self.is_open = False
                self._emit(True)
            except Exception:
                log.exception("relay off failed")

    def open_for(self, seconds: float) -> bool:
        """Relay on now, off by a timer: returns at once so the camera loop keeps running while the door is held
        open for a lecture. A later call can only extend the hold, never shorten it."""
        import threading
        import time as _t
        with self._hold_lock:
            end = _t.monotonic() + seconds
            if self._hold_timer is not None and self._hold_end >= end:
                return True
            try:
                self._dev.on()
                self.is_open = True
                self._emit(False)
            except Exception:
                log.exception("relay failure")
                return False
            if self._hold_timer is not None:
                self._hold_timer.cancel()
            self._hold_end = end
            def _off():
                try:
                    self._dev.off()
                    self.is_open = False
                    self._emit(True)
                except Exception:
                    log.exception("relay off failed")
            self._hold_timer = threading.Timer(seconds, _off)
            self._hold_timer.daemon = True
            self._hold_timer.start()
            return True

    def secure(self) -> None:
        """Lock now: cancel any hold timer and de-energise the relay (fail-secure)."""
        with self._hold_lock:
            if self._hold_timer is not None:
                self._hold_timer.cancel()
                self._hold_timer = None
            self._hold_end = 0.0
            try:
                self._dev.off()
                self.is_open = False
                self._emit(True)
            except Exception:
                log.exception("relay off failed")

    def close(self):
        if self._hold_timer is not None:
            self._hold_timer.cancel()
        try:
            self._dev.off(); self._dev.close()
        except Exception:
            pass


def make_lock(cfg):
    if cfg.lock_driver == "gpio":
        return GpioRelayLock(cfg.lock_gpio_pin, cfg.lock_active_high)
    return DryRunLock()
