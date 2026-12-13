"""Room module for the Raspberry Pi door node: indicator LEDs, presence sensors (4x PIR + 2x sound) and the
"lock the room once the lecture is over and nobody is inside" rule.

Scenario (all timings are env-configurable, see node_config.py):
  WAITING  all LEDs off    - door secured, nobody in front of the camera. The red LED blinks only while the
                             camera sees someone (until the decision arrives); a refusal keeps it steady for a few s.
  GRANTED  green LED       - the door node got a GRANT (short confirmation, then SESSION or WAITING)
  SESSION  green steady    - a lecture session is open on the backend (attendance is being taken). Every
                             `check_every` seconds the PIR/sound sensors report whether anyone is inside.
  CLOSING  green steady    - the session was closed (attendance file approved). Watching for an empty room.
  WARNING  yellow blinks   - the room has been empty for `empty_after` s: it will be secured in `warn` s.
                             Any movement/sound cancels it.
  then the lock is secured (relay off) and all LEDs go dark again.
Nobody is ever locked IN by this module: it only decides when the door stops being held open. The solenoid is
fail-secure, so people inside need a mechanical/exit-button way out (see README).
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field

log = logging.getLogger("aiu.room")


@dataclass
class RoomCfg:
    grant_show: float = 4.0        # seconds the green "granted" confirmation is shown
    check_every: float = 300.0     # report presence this often during a lecture
    empty_after: float = 300.0     # no motion/sound for this long after the lecture => start the warning
    warn: float = 60.0             # yellow blink period before the lock is secured
    sound_pulses: int = 3          # a real sound = this many edges ...
    sound_window: float = 0.6      # ... inside this many seconds (one click is ignored)


@dataclass
class Sample:
    pir: tuple = (False, False)          # one flag per PIR sensor (1-4); pir[0] faces the door
    sound: bool = False

    @property
    def motion(self) -> bool:
        return any(self.pir)

    @property
    def active(self) -> bool:
        return self.motion or self.sound


class SoundFilter:
    """Digital sound output -> 'real sound' (several edges in a short window), so a single click is ignored."""

    def __init__(self, pulses: int = 3, window: float = 0.6):
        self.need, self.win = pulses, window
        self.edges: list = []
        self.prev = False

    def feed(self, now: float, level: bool) -> bool:
        if level and not self.prev:
            self.edges.append(now)
        self.prev = level
        self.edges = [t for t in self.edges if now - t <= self.win]
        return len(self.edges) >= self.need


class RoomController:
    """Pure state machine: no hardware, time is passed in. Outputs are read from `leds` / `pending_beeps`
    and the `want_secure` / `report` hooks."""

    def __init__(self, cfg: RoomCfg = None):
        self.cfg = cfg or RoomCfg()
        self.state = "WAITING"
        self.leds = {"red": "off", "green": "off", "yellow": "off"}
        self._face_hold = 0.0           # >0: the camera saw someone, keep the red LED blinking this many seconds
        self._face_until = 0.0
        self._deny_pending = False
        self._deny_until = 0.0
        self.pending_beeps: list = []
        self.notes: list = []           # (kind, text) for the Door Monitor; drained by the runner
        self.want_secure = False        # set True once when the room should be locked now
        self.occupied = False
        self.report_due = False         # set True when the occupancy value changed or a periodic check is due
        self._t_state = 0.0
        self._last_active = 0.0
        self._last_check = 0.0
        self._session_seen = False

    # --- events from the door node -------------------------------------------------------------
    def on_grant(self, now: float):
        self._enter("GRANTED", now)
        self._last_active = now
        self.pending_beeps.append("ok")

    def on_face(self, hold: float = 3.0):
        """The camera sees someone in front of the door: red blinks while we wait for the decision."""
        self._face_hold = max(self._face_hold, hold)

    def on_denied(self):
        self.pending_beeps.append("denied")
        self._deny_pending = True
        self._face_until = 0.0

    # --- tick (every ~50 ms) ---------------------------------------------------------------------
    def update(self, now: float, s: Sample, session_open: bool):
        if s.active:
            self._last_active = now
        occ = (now - self._last_active) < self.cfg.empty_after and self._last_active > 0
        if occ != self.occupied:
            self.occupied, self.report_due = occ, True
            self.notes.append(("room_occupancy", "Someone is inside" if occ else "Room looks empty"))

        c = self.cfg
        if self._face_hold:
            self._face_until, self._face_hold = now + self._face_hold, 0.0
        if self._deny_pending:
            self._deny_until, self._deny_pending = now + 3.0, False
        if self.state == "GRANTED" and now - self._t_state >= c.grant_show:
            self._enter("SESSION" if session_open else "WAITING", now)
        elif self.state == "WAITING" and session_open:
            self._enter("SESSION", now)                    # e.g. the lecture was started by an admin
        elif self.state == "SESSION":
            if now - self._last_check >= c.check_every:
                self._last_check, self.report_due = now, True
            if not session_open:
                self._enter("CLOSING", now)
        elif self.state == "CLOSING":
            if session_open:
                self._enter("SESSION", now)
            elif now - self._last_active >= c.empty_after:
                self._enter("WARNING", now)
        elif self.state == "WARNING":
            if s.active or session_open:
                self._enter("CLOSING" if not session_open else "SESSION", now)
                self._last_active = now
            elif now - self._t_state >= c.warn:
                self.want_secure = True
                self.pending_beeps.append("lock")
                self._enter("WAITING", now)
        if self.state == "WAITING":
            self.leds = {"red": "on" if now < self._deny_until else ("blink" if now < self._face_until else "off"),
                         "green": "off", "yellow": "off"}

    def _enter(self, st: str, now: float):
        self.state, self._t_state = st, now
        self.leds = {"WAITING": {"red": "off", "green": "off", "yellow": "off"},
                     "GRANTED": {"red": "off", "green": "on", "yellow": "off"},
                     "SESSION": {"red": "off", "green": "on", "yellow": "off"},
                     "CLOSING": {"red": "off", "green": "on", "yellow": "off"},
                     "WARNING": {"red": "off", "green": "off", "yellow": "blink"}}[st]
        if st == "WARNING":
            self.pending_beeps.append("warn")
        log.info("room state -> %s", st)
        self.notes.append(("room_state", {"WAITING": "Door secured, waiting for the lecturer", "GRANTED": "Access granted",
                                          "SESSION": "Lecture in progress", "CLOSING": "Lecture ended, watching the room",
                                          "WARNING": "Room is empty: door will be secured soon"}[st]))


# ------------------------------------------------------------------------------------------------
# Hardware
# ------------------------------------------------------------------------------------------------
@dataclass
class RoomPins:
    pir: tuple = (5, 6)
    sound: tuple = (16, 20)
    red: int = 17
    green: int = 27
    yellow: int = 22
    buzzer: int = 23
    sound_active_high: bool = True


class DryRunRoomIO:
    """No hardware: inputs read as 'nobody', outputs are only logged. Tests can inject `sample`."""
    name = "dryrun"

    def __init__(self):
        self.sample = Sample()
        self.led_modes = {}
        self.beeps = []

    def read(self, now: float) -> Sample:
        return self.sample

    def set_led(self, colour: str, mode: str):
        if self.led_modes.get(colour) != mode:
            self.led_modes[colour] = mode
            log.info("DRY-RUN LED %s -> %s", colour, mode)

    def beep(self, kind: str):
        self.beeps.append(kind)
        log.info("DRY-RUN beep: %s", kind)

    def close(self):
        pass


class GpioRoomIO:
    name = "gpio"
    PATTERNS = {"ok": (0.12, 1), "denied": (0.4, 1), "warn": (0.15, 3), "lock": (0.6, 1)}

    def __init__(self, pins: RoomPins, cfg: RoomCfg, factories=None):
        if factories is None:
            from gpiozero import LED, Buzzer, DigitalInputDevice   # imported lazily: not installed off-Pi
            factories = (DigitalInputDevice, LED, Buzzer)
        inp, led, buz = factories
        self.pins = pins
        self.pir = [inp(p, pull_up=False) for p in pins.pir]
        self.snd = [inp(p, pull_up=False) for p in pins.sound]
        self.filters = [SoundFilter(cfg.sound_pulses, cfg.sound_window) for _ in self.snd]
        self.leds = {"red": led(pins.red), "green": led(pins.green), "yellow": led(pins.yellow)}
        self.buzzer = buz(pins.buzzer)
        self._modes = {}

    def read(self, now: float) -> Sample:
        pir = tuple(bool(d.value) for d in self.pir)
        snd = False
        for d, f in zip(self.snd, self.filters):
            level = bool(d.value) if self.pins.sound_active_high else not bool(d.value)
            snd = f.feed(now, level) or snd
        return Sample(pir, snd)

    def set_led(self, colour: str, mode: str):
        if self._modes.get(colour) == mode:
            return
        self._modes[colour] = mode
        d = self.leds[colour]
        d.off()
        if mode == "on":
            d.on()
        elif mode == "blink":
            d.blink(on_time=0.5, off_time=0.5)

    def beep(self, kind: str):
        t, n = self.PATTERNS.get(kind, (0.1, 1))
        self.buzzer.beep(on_time=t, off_time=0.12, n=n, background=True)

    def close(self):
        for d in list(self.leds.values()) + [self.buzzer] + self.pir + self.snd:
            try:
                d.close()
            except Exception:
                pass


class RoomRunner:
    """Glues the controller to the hardware, the lock and the backend. Runs in its own thread."""

    def __init__(self, ctrl: RoomController, io, lock, client, session_open_fn, clock=time.monotonic, note_fn=None):
        self.ctrl, self.io, self.lock, self.client = ctrl, io, lock, client
        self.note_fn = note_fn
        self.session_open_fn, self.clock = session_open_fn, clock
        self._last_sample = Sample()

    def step(self):
        now = self.clock()
        s = self.io.read(now)
        self._last_sample = s
        c = self.ctrl
        if getattr(self.lock, "is_open", False) and c.state == "WAITING":
            c.on_grant(now)          # the door was opened by ANY route (face, admin, lecture): green on
        c.update(now, s, bool(self.session_open_fn()))
        for colour, mode in c.leds.items():
            self.io.set_led(colour, mode)
        while c.notes:
            kind, text = c.notes.pop(0)
            if self.note_fn:
                self.note_fn(kind, text)
        while c.pending_beeps:
            self.io.beep(c.pending_beeps.pop(0))
        if c.want_secure:
            c.want_secure = False
            secure = getattr(self.lock, "secure", None)
            if secure:
                secure()
            log.info("room empty: door secured")
        if c.report_due:
            c.report_due = False
            try:
                self.client.occupancy(c.occupied, s.motion, s.sound)
            except Exception as exc:    # never let a network problem stop the loop
                log.warning("occupancy report failed: %s", type(exc).__name__)

    def run(self, stop: threading.Event, period: float = 0.05):
        log.info("room module running (red blinks until a lecturer is granted)")
        try:
            while not stop.is_set():
                try:
                    self.step()
                except Exception:
                    log.exception("room step failed (will retry)")
                    stop.wait(1.0)
                    continue
                stop.wait(period)
        finally:
            self.io.close()
