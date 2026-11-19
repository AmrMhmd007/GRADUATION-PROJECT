"""Physical lock drivers. unlock() returns True only if the actuator was actually driven.
`dryrun` never touches hardware (default) so the whole pipeline can be rehearsed safely."""
from __future__ import annotations

import logging
import time

log = logging.getLogger("aiu.lock")


class DryRunLock:
    name = "dryrun"

    def __init__(self):
        self.unlocks = 0

    def unlock(self, seconds: float) -> bool:
        self.unlocks += 1
        log.warning("DRY-RUN: door would unlock for %.1fs (no hardware driven)", seconds)
        return False  # honest: nothing physical happened, so the ack reports unlocked=false


class GpioRelayLock:
    name = "gpio"

    def __init__(self, pin: int, active_high: bool = True, device_factory=None):
        if device_factory is None:
            from gpiozero import OutputDevice  # imported lazily: not installed off-Pi
            device_factory = OutputDevice
        self._dev = device_factory(pin, active_high=active_high, initial_value=False)

    def unlock(self, seconds: float) -> bool:
        try:
            self._dev.on()
            time.sleep(seconds)
            return True
        except Exception:
            log.exception("relay failure")
            return False
        finally:
            try:
                self._dev.off()      # always re-lock, even after errors
            except Exception:
                log.exception("relay off failed")

    def close(self):
        try:
            self._dev.off(); self._dev.close()
        except Exception:
            pass


def make_lock(cfg):
    if cfg.lock_driver == "gpio":
        return GpioRelayLock(cfg.lock_gpio_pin, cfg.lock_active_high)
    return DryRunLock()
