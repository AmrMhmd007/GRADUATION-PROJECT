"""Room module: scenario state machine, sound filter, runner wiring, config. No hardware needed."""
import room as R
from node_config import ConfigError, load_config

import pytest

ENV = {"AIU_BACKEND_URL": "http://h:8000", "AIU_DOOR_CODE": "LAB301", "FACE_NODE_API_KEY": "k" * 40}
QUIET, MOVE = R.Sample(), R.Sample(pir=(False, True, False, False))
CFG = R.RoomCfg(grant_show=4, check_every=300, empty_after=300, warn=60)


def run(c, t, secs, sample, session_open, step=1.0):
    end = t + secs
    while t < end:
        c.update(t, sample, session_open)
        t += step
    return t


def test_full_scenario():
    c = R.RoomController(CFG)
    assert c.state == "WAITING" and c.leds["red"] == "off"            # idle: dark until the camera sees someone
    t = 10.0
    c.on_grant(t)
    assert c.state == "GRANTED" and c.leds["green"] == "on" and c.pending_beeps == ["ok"]
    t = run(c, t, 5, MOVE, session_open=True)                         # lecturer walks in
    assert c.state == "SESSION" and c.leds["green"] == "on"
    c.report_due = False
    t = run(c, t, 301, MOVE, True)                                    # periodic check while the lecture runs
    assert c.occupied is True
    t = run(c, t, 10, QUIET, False)                                   # attendance file approved -> session closed
    assert c.state == "CLOSING"
    t = run(c, t, 200, QUIET, False)
    assert c.state == "CLOSING" and not c.want_secure                 # not empty long enough yet
    t = run(c, t, 120, QUIET, False)
    assert c.state == "WARNING" and c.leds["yellow"] == "blink"       # empty -> yellow blinks
    t = run(c, t, 61, QUIET, False)
    assert c.want_secure is True and c.state == "WAITING" and c.leds["red"] == "off"


def test_movement_cancels_the_warning():
    c = R.RoomController(CFG)
    c.on_grant(0)
    t = run(c, 0, 5, QUIET, True)
    t = run(c, t, 5, QUIET, False)
    t = run(c, t, 320, QUIET, False)
    assert c.state == "WARNING"
    t = run(c, t, 5, MOVE, False)                                     # someone is still inside
    assert c.state == "CLOSING" and not c.want_secure
    run(c, t, 20, QUIET, False)
    assert not c.want_secure


def test_never_secures_while_a_session_is_open():
    c = R.RoomController(CFG)
    c.on_grant(0)
    run(c, 0, 3000, QUIET, True)                                      # a quiet exam: nobody moves for 50 min
    assert c.state == "SESSION" and not c.want_secure


def test_sound_filter_ignores_a_click_but_hears_a_burst():
    f = R.SoundFilter(3, 0.6)
    assert not f.feed(0.0, True) and not f.feed(0.05, False)
    assert not f.feed(2.0, True)                                      # a single click
    heard = False
    for i in range(4):
        heard |= f.feed(5.0 + i * 0.1, True); f.feed(5.0 + i * 0.1 + 0.05, False)
    assert heard


def test_runner_reports_occupancy_and_secures_the_lock():
    class Lock:
        secured = 0
        def secure(self): self.secured += 1
    class Client:
        def __init__(self): self.reports = []
        def occupancy(self, o, m, s): self.reports.append((o, m, s))
    now = [100.0]
    io, lock, client = R.DryRunRoomIO(), Lock(), Client()
    c = R.RoomController(R.RoomCfg(grant_show=1, empty_after=5, warn=2))
    state = {"open": True}
    runner = R.RoomRunner(c, io, lock, client, lambda: state["open"], clock=lambda: now[0])
    c.on_grant(now[0])
    io.sample = MOVE
    runner.step()
    assert client.reports and client.reports[-1][0] is True and io.led_modes["green"] == "on"
    io.sample = QUIET
    for _ in range(3):
        now[0] += 1; runner.step()
    assert c.state == "SESSION"
    state["open"] = False
    for _ in range(40):
        now[0] += 1; runner.step()
    assert lock.secured == 1 and io.led_modes["red"] == "off" and "lock" in io.beeps
    assert client.reports[-1][0] is False


def test_config_defaults_and_pin_clash():
    cfg = load_config(dict(ENV))
    assert cfg.room_driver == "off" and cfg.lock_gpio_pin == 18 and cfg.room_pir_pins == (5, 6)
    assert load_config({**ENV, "AIU_ROOM_PIR_PINS": "5,6,13,19"}).room_pir_pins == (5, 6, 13, 19)
    with pytest.raises(ConfigError):
        load_config({**ENV, "AIU_ROOM_PIR_PINS": "5,6,13,19,20"})
    assert load_config({**ENV, "AIU_ROOM": "dryrun"}).room_driver == "dryrun"
    with pytest.raises(ConfigError):
        load_config({**ENV, "AIU_ROOM": "gpio", "AIU_LOCK_DRIVER": "gpio", "AIU_LOCK_GPIO_PIN": "17"})   # red LED pin
    with pytest.raises(ConfigError):
        load_config({**ENV, "AIU_ROOM": "bad"})


def test_state_changes_are_sent_to_the_door_monitor():
    seen = []
    c = R.RoomController(R.RoomCfg(grant_show=1, empty_after=5, warn=2))
    io, client = R.DryRunRoomIO(), type("C", (), {"occupancy": lambda *a: None})()
    runner = R.RoomRunner(c, io, type("L", (), {"secure": lambda s: None})(), client, lambda: True, clock=lambda: 10.0,
                          note_fn=lambda k, t: seen.append((k, t)))
    c.on_grant(10.0)
    runner.step()
    assert ("room_state", "Access granted") in seen


def test_red_blinks_only_while_a_face_is_in_front_and_stays_steady_after_a_refusal():
    c = R.RoomController(R.RoomCfg())
    c.update(0.0, R.Sample(), False)
    assert c.leds["red"] == "off"                       # idle: dark
    c.on_face(2.0)
    c.update(1.0, R.Sample(), False)
    assert c.leds["red"] == "blink"                     # someone is there
    c.update(4.0, R.Sample(), False)
    assert c.leds["red"] == "off"                       # they left
    c.on_face(5.0); c.update(5.0, R.Sample(), False)
    c.on_denied(); c.update(6.0, R.Sample(), False)
    assert c.leds["red"] == "on"                        # refused: steady red for a moment
    c.update(10.0, R.Sample(), False)
    assert c.leds["red"] == "off"
    c.on_face(5.0); c.update(11.0, R.Sample(), False)
    c.on_grant(11.0); c.update(11.1, R.Sample(), False)
    assert c.leds["green"] == "on" and c.leds["red"] == "off"


def test_green_turns_on_whenever_the_lock_is_open_by_any_route():
    class Lock:
        is_open = False
        def secure(self): pass
    class IO:
        def __init__(self): self.led_modes = {}; self.beeps = []
        def read(self, now): return R.Sample()
        def set_led(self, c, m): self.led_modes[c] = m
        def beep(self, k): self.beeps.append(k)
        def close(self): pass
    class Client:
        def occupancy(self, *a, **k): pass
    lock, io = Lock(), IO()
    t = [0.0]
    run = R.RoomRunner(R.RoomController(R.RoomCfg(grant_show=4)), io, lock, Client(), lambda: False, clock=lambda: t[0])
    run.step()
    assert io.led_modes["green"] == "off"
    lock.is_open = True                    # e.g. an admin let someone in: no face attempt involved
    t[0] = 1.0; run.step()
    assert io.led_modes["green"] == "on" and io.led_modes["red"] == "off"
