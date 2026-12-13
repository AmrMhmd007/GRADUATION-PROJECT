#!/usr/bin/env python3
"""Bench check of the room hardware, one part at a time (run on the Raspberry Pi, nothing else running).

  python3 hw_check.py leds       # red, green, yellow light up one after the other
  python3 hw_check.py buzzer     # three beeps
  python3 hw_check.py relay      # relay clicks twice (lock must be DISCONNECTED the first time)
  python3 hw_check.py sensors    # prints every PIR / sound change for 60 s (wave your hand, clap)
Pins come from the same defaults as the node (BCM numbers; see ROOM_MODULE.md). Override with the AIU_ROOM_* env vars.
"""
import os
import sys
import time

from room import RoomPins


def pins():
    p = RoomPins()
    env = os.environ
    def lst(k, d):
        return tuple(int(x) for x in env[k].split(",")) if env.get(k) else d
    leds = lst("AIU_ROOM_LED_PINS", (p.red, p.green, p.yellow))
    return RoomPins(pir=lst("AIU_ROOM_PIR_PINS", p.pir), sound=lst("AIU_ROOM_SOUND_PINS", p.sound),
                    red=leds[0], green=leds[1], yellow=leds[2], buzzer=int(env.get("AIU_ROOM_BUZZER_PIN", p.buzzer)))


def leds(p):
    from gpiozero import LED
    for name, pin in (("red", p.red), ("green", p.green), ("yellow", p.yellow)):
        d = LED(pin)
        print(f"{name} LED on GPIO{pin}: ON for 2 s ...")
        d.on(); time.sleep(2); d.off(); d.close()
    print("done. Which one did not light? check its resistor, leg direction (long leg toward the Pi pin) and wire.")


def buzzer(p):
    from gpiozero import Buzzer
    b = Buzzer(p.buzzer)
    print(f"buzzer on GPIO{p.buzzer}: 3 beeps")
    b.beep(on_time=0.2, off_time=0.2, n=3, background=False); b.close()


def relay(p):
    from gpiozero import OutputDevice
    pin = int(os.environ.get("AIU_LOCK_GPIO_PIN", "26"))
    active_high = os.environ.get("AIU_LOCK_ACTIVE_HIGH", "false").lower() in ("1", "true", "yes")
    r = OutputDevice(pin, active_high=active_high, initial_value=False)
    print(f"relay on GPIO{pin} (active_high={active_high}): two clicks")
    for _ in range(2):
        r.on(); time.sleep(1.5); r.off(); time.sleep(1.5)
    r.close()
    print("If you heard no click, try AIU_LOCK_ACTIVE_HIGH=true python3 hw_check.py relay")


def sensors(p):
    from gpiozero import DigitalInputDevice
    devs = [(f"PIR{i + 1}", DigitalInputDevice(pin, pull_up=False)) for i, pin in enumerate(p.pir)]
    devs += [(f"Sound{i + 1}", DigitalInputDevice(pin, pull_up=False)) for i, pin in enumerate(p.sound)]
    print("Watching 60 s. PIRs need ~45 s to warm up after power-up. Wave a hand / clap. Ctrl+C to stop.")
    last = {n: None for n, _ in devs}
    end = time.time() + 60
    try:
        while time.time() < end:
            for n, d in devs:
                v = int(d.value)
                if v != last[n]:
                    last[n] = v
                    print(f"{time.strftime('%H:%M:%S')}  {n:7s} -> {'ACTIVE' if v else 'idle'}")
            time.sleep(0.05)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    cmds = {"leds": leds, "buzzer": buzzer, "relay": relay, "sensors": sensors}
    if len(sys.argv) != 2 or sys.argv[1] not in cmds:
        print(__doc__); sys.exit(2)
    cmds[sys.argv[1]](pins())
