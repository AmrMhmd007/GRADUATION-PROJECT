# Hardware verification procedures (Raspberry Pi room module)

Status legend: **DONE** = performed on the real device and observed; **TODO** = not yet performed. Nothing below is marked DONE unless
a person watched it happen. Record the result and date in the table at the end.

Safety: GPIO is 3.3 V only. The solenoid is powered by its own 12 V supply, never from the Pi. Unplug the 12 V adapter before changing wiring.
Keep the lock disconnected the first time the relay is tested.

All commands run on the Pi (`ssh aiu@aiu.local`). Stop the service first so nothing else holds the pins:

    sudo systemctl stop aiu-face-node
    cd /opt/aiu-face-node   # or ~/face_node

## 0. Pre-checks
1. `python3 hw_check.py leds` - red, green, yellow light one after the other (2 s each). Current mapping: red GPIO27, green GPIO17, yellow GPIO22.
2. `python3 hw_check.py relay` - relay clicks twice (lock DISCONNECTED). Relay on GPIO18, active-low (`AIU_LOCK_ACTIVE_HIGH=false`).

## 1. PIR sensors (GPIO5, GPIO6)
1. `python3 hw_check.py sensors` (prints every change for 60 s).
2. Stay still 30 s: expect no PIR "motion" lines after the PIR warm-up (about 30-60 s after power-on).
3. Wave a hand in front of the first PIR: expect `PIR ... 1`, then `0` after its hold time. Repeat for the second PIR.
4. Pass: each PIR changes only when you move in its field of view. Fail: constant 1 (adjust sensitivity/delay potentiometers) or never changes (check 5 V supply and signal wire, 3.3 V logic level).

## 2. Sound sensors (GPIO16, GPIO20)
1. Same `sensors` command. Clap once near each sensor.
2. Expect a change on the nearest sensor only. If it is inverted, set `AIU_ROOM_SOUND_ACTIVE_HIGH=false` in `/etc/aiu-face-node/node.env`.
3. Tune the sensor's potentiometer so normal room noise does not trigger it.

## 3. Buzzer (GPIO23)
1. `python3 hw_check.py buzzer` - expect three beeps. Active buzzer: steady tone; passive buzzer would need PWM (not supported by this test).

## 4. Yellow LED scenario (room "warning" state)
Set short timers for the bench test in `/etc/aiu-face-node/node.env` (restore afterwards):

    AIU_ROOM=gpio
    AIU_ROOM_EMPTY_SECONDS=60
    AIU_ROOM_WARN_SECONDS=20
    AIU_ROOM_CHECK_SECONDS=30

1. `sudo systemctl start aiu-face-node; journalctl -u aiu-face-node -f`
2. Open the door with an authorized face (green LED, relay opens, then closes after the unlock time).
3. Walk out and stay out of the PIR/sound range. After about 60 s with no motion and no sound expect the yellow LED and the buzzer warning.
4. Walk back in during the 20 s warning: expect the warning to cancel (yellow off) and the room to stay open/occupied.
5. Repeat and stay out: after the warning the relay must de-energise (door secured) and the dashboard shows the room empty and locked.
6. Pass criteria: every transition appears in the journal (`room_state`) and in the dashboard's Live now / room events.

## 5. Automatic empty-room security workflow (end to end)
1. Dashboard open on the admin account (Live now card visible).
2. Doctor opens the room by face. Live now shows the lecture and occupied.
3. Doctor requests attendance / ends the lecture. Room becomes empty (no PIR, no sound for the configured time).
4. Expect: yellow + buzzer warning, then secure. The dashboard must show "Locked" only after the node's report (a pending state appears first if the admin pressed Lock).
5. Admin presses Unlock on the dashboard: the card shows "UNLOCKING... waiting for the door", then "UNLOCKED" within about 2 s of the relay clicking. Unplug the Pi's network cable and press Unlock again: after the timeout (20 s) the card must say the command was not confirmed and stay "LOCKED".

## 6. Result log

| Test | Status | Date | Observer | Notes |
|---|---|---|---|---|
| LEDs (red/green/yellow) | DONE (red, green) / TODO (yellow in scenario) | | | red/green verified earlier |
| Relay + lock via dashboard | DONE | | | open/close observed |
| PIR sensors | TODO | | | |
| Sound sensors | TODO | | | |
| Buzzer | TODO | | | |
| Yellow LED warning scenario | TODO | | | |
| Auto-secure of empty room | TODO | | | |
| Pending/confirm/timeout of admin Lock/Unlock on the real relay | TODO | | | needs the updated node deployed (`./deploy_pi.sh`) |
