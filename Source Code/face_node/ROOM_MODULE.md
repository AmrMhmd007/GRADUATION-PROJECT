# Room module (LEDs, PIR + sound sensors, auto-secure)

Runs on the same Raspberry Pi 4 as the face door node (no ESP32/Arduino needed). Off by default.

## Enable
In `/etc/aiu-face-node/node.env` (see `node.env.example`):

```
AIU_ROOM=dryrun        # first: logs only, nothing driven
AIU_ROOM=gpio          # real LEDs + sensors
AIU_LOCK_DRIVER=gpio
AIU_LOCK_GPIO_PIN=18
AIU_LOCK_ACTIVE_HIGH=false   # blue JQC3F relay module: switches ON when IN is LOW
```
Then `sudo systemctl restart aiu-face-node` and watch `journalctl -u aiu-face-node -f`.

## Wiring (BCM numbers, physical pin in brackets)
| Part | Pin |
|---|---|
| PIR 1 (door side) / PIR 2 (up to 4 supported: GPIO13 (33), 19 (35)) | GPIO5 (29) / GPIO6 (31) |
| Sound 1 / 2 (D0) | GPIO16 (36) / 20 (38) |
| Relay IN | GPIO18 (12) |
| Red / green / yellow LED (220 ohm each) | GPIO17 (11) / 27 (13) / 22 (15) |
| Active buzzer | GPIO23 (16) |
PIR and relay VCC: 5V (pin 2/4). Sound VCC: 3.3V (pin 1). Common GND. The solenoid has its own 12V supply
through the relay contacts: 12V+ -> COM (middle screw), solenoid -> NO (left screw), other solenoid wire -> 12V-,
1N4007 diode across the coil. Never power the solenoid from the Pi.

## Scenario
| State | LEDs | When |
|---|---|---|
| WAITING | red blinks | door secured, waiting for the lecturer's face |
| GRANTED | green | the backend answered GRANT (+ short beep) |
| SESSION | green | a lecture session is open (attendance being taken); presence is reported every 5 min |
| CLOSING | green | session closed (attendance file approved); watching for an empty room |
| WARNING | yellow blinks | no motion/sound for 5 min after the lecture; any movement cancels it |
| then | red blinks | after 60 s the lock is secured and the room is reported empty |

The room is **never** secured while a session is open (a quiet exam is not an empty room). Presence is reported to
`Door.occupied` through `POST /api/face/node/occupancy`; the session state comes from `/api/face/node/schedule`.

## Safety
The solenoid is fail-secure. People inside must always have a way out (mechanical knob or an exit button
wired to release the door). This module does not provide one - install it before using the room for real.

## Not yet tested on real hardware
Everything here is unit-tested with simulated sensors only. Test in this order: LEDs -> buzzer -> relay without
the lock (listen for the click) -> sensors (`AIU_ROOM=dryrun` plus a log) -> lock.
