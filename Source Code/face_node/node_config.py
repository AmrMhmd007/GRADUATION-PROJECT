"""Configuration for the Raspberry Pi face door node (environment variables only; no secrets in code).

The shared node key is read from FACE_NODE_API_KEY or, preferably, from the file named by
AIU_NODE_KEY_FILE (which must not be readable by group/others).
"""
from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from urllib.parse import urlparse


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class NodeConfig:
    backend_url: str
    door_code: str
    node_id: str
    node_key: str = ""
    camera: str = "opencv"            # picamera2 | opencv | file
    camera_index: int = 0
    camera_file: str = ""             # for CAMERA=file (dry runs / bench tests only)
    liveness_mode: str = "blink"      # blink | none  (none => liveness_passed is ALWAYS false)
    lock_driver: str = "dryrun"       # dryrun | gpio
    lock_gpio_pin: int = 18
    lock_active_high: bool = True
    unlock_seconds: float = 5.0
    admin_unlock_seconds: float = 120.0   # door stays open this long after an admin approves an entry
    request_timeout: float = 5.0
    cooldown_seconds: float = 3.0
    require_https: bool = False
    min_quality: float = 0.4
    liveness_window_seconds: float = 5.0
    template_cache: str = "/var/lib/aiu-face-node/templates.enc"
    sync_seconds: float = 15.0
    profile_dir: str = "/var/lib/aiu-face-node/profiles"
    room_driver: str = "off"          # off | dryrun | gpio : LEDs + PIR/sound sensors + auto-secure (room.py)
    room_pir_pins: tuple = (5, 6)
    room_sound_pins: tuple = (16, 20)
    room_led_pins: tuple = (17, 27, 22)      # red, green, yellow
    room_buzzer_pin: int = 23
    room_sound_active_high: bool = True
    room_check_every: float = 300.0
    room_empty_after: float = 300.0
    room_warn: float = 60.0
    live_view: bool = True            # AIU_LIVE_VIEW=off: never send camera frames to the admin Door Monitor

    def __repr__(self):  # never print the key
        return f"NodeConfig(backend={self.backend_url}, door={self.door_code}, node={self.node_id}, key=<hidden>)"


def _bool(v: str, default: bool) -> bool:
    return default if v in (None, "") else v.strip().lower() in ("1", "true", "yes", "on")


def _read_key(env) -> str:
    path = env.get("AIU_NODE_KEY_FILE", "").strip()
    if path:
        try:
            mode = os.stat(path).st_mode
        except OSError as exc:
            raise ConfigError(f"Cannot read AIU_NODE_KEY_FILE: {exc.strerror}")
        if mode & (stat.S_IRWXG | stat.S_IRWXO):
            raise ConfigError("AIU_NODE_KEY_FILE must be readable only by its owner (chmod 600)")
        with open(path, "r", encoding="utf-8") as fh:
            return fh.read().strip()
    return env.get("FACE_NODE_API_KEY", "").strip()


def _pins(v: str, default: tuple, n, max_n=None) -> tuple:
    try:
        pins = tuple(int(x) for x in v.split(",")) if v and v.strip() else default
    except ValueError:
        raise ConfigError("GPIO pin lists must be comma-separated numbers")
    hi = max_n or n
    if not n <= len(pins) <= hi or any(not 2 <= x <= 27 for x in pins):
        raise ConfigError(f"expected {n}" + (f" to {hi}" if hi != n else "") + " BCM pin numbers between 2 and 27")
    return pins


def load_config(env=None) -> NodeConfig:
    env = os.environ if env is None else env
    url = env.get("AIU_BACKEND_URL", "").strip().rstrip("/")
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname or p.username or p.password or p.path not in ("", "/"):
        raise ConfigError("AIU_BACKEND_URL must be like http://172.20.10.4:8000 (scheme + host + port only)")
    door = env.get("AIU_DOOR_CODE", "").strip()
    if not door:
        raise ConfigError("AIU_DOOR_CODE is required (must equal the door's code in the dashboard)")
    key = _read_key(env)
    if not key:
        raise ConfigError("The node key is missing: set AIU_NODE_KEY_FILE (recommended) or FACE_NODE_API_KEY")
    require_https = _bool(env.get("AIU_REQUIRE_HTTPS"), False)
    if require_https and p.scheme != "https":
        raise ConfigError("AIU_REQUIRE_HTTPS is on but AIU_BACKEND_URL is not https")
    camera = env.get("AIU_CAMERA", "opencv").strip()
    lock = env.get("AIU_LOCK_DRIVER", "dryrun").strip()
    live = env.get("AIU_LIVENESS_MODE", "blink").strip()
    if camera not in ("picamera2", "opencv", "file") or lock not in ("dryrun", "gpio") or live not in ("blink", "none"):
        raise ConfigError("Invalid AIU_CAMERA / AIU_LOCK_DRIVER / AIU_LIVENESS_MODE")
    unlock = float(env.get("AIU_UNLOCK_SECONDS", "5"))
    if not 1 <= unlock <= 30:
        raise ConfigError("AIU_UNLOCK_SECONDS must be between 1 and 30")
    room = env.get("AIU_ROOM", "off").strip()
    if room not in ("off", "dryrun", "gpio"):
        raise ConfigError("AIU_ROOM must be off, dryrun or gpio")
    pir = _pins(env.get("AIU_ROOM_PIR_PINS", ""), (5, 6), 1, 4)       # 1-4 PIR sensors; the first one faces the door
    snd = _pins(env.get("AIU_ROOM_SOUND_PINS", ""), (16, 20), 2)
    leds = _pins(env.get("AIU_ROOM_LED_PINS", ""), (17, 27, 22), 3)
    buzzer = int(env.get("AIU_ROOM_BUZZER_PIN", "23"))
    relay = int(env.get("AIU_LOCK_GPIO_PIN", "18"))
    if room == "gpio":
        used = list(pir) + list(snd) + list(leds) + [buzzer] + ([relay] if lock == "gpio" else [])
        if len(used) != len(set(used)):
            raise ConfigError("A GPIO pin is used twice (lock relay / LEDs / sensors / buzzer): fix AIU_LOCK_GPIO_PIN and AIU_ROOM_* pins")
    return NodeConfig(
        backend_url=url, door_code=door, node_id=env.get("AIU_NODE_ID", f"face-door-{door}").strip(), node_key=key,
        camera=camera, camera_index=int(env.get("AIU_CAMERA_INDEX", "0")), camera_file=env.get("AIU_CAMERA_FILE", ""),
        liveness_mode=live, lock_driver=lock, lock_gpio_pin=int(env.get("AIU_LOCK_GPIO_PIN", "18")),
        lock_active_high=_bool(env.get("AIU_LOCK_ACTIVE_HIGH"), True), unlock_seconds=unlock, admin_unlock_seconds=float(env.get("AIU_ADMIN_UNLOCK_SECONDS", "120")),
        request_timeout=float(env.get("AIU_REQUEST_TIMEOUT", "5")), cooldown_seconds=float(env.get("AIU_COOLDOWN_SECONDS", "3")),
        require_https=require_https, min_quality=float(env.get("AIU_MIN_QUALITY", "0.4")),
        liveness_window_seconds=float(env.get("AIU_LIVENESS_SECONDS", "8")),
        template_cache=env.get("AIU_TEMPLATE_CACHE", "/var/lib/aiu-face-node/templates.enc"), sync_seconds=float(env.get("AIU_SYNC_SECONDS", "15")),
        profile_dir=env.get("AIU_PROFILE_DIR", "/var/lib/aiu-face-node/profiles"),
        room_driver=room, room_pir_pins=pir, room_sound_pins=snd, room_led_pins=leds, room_buzzer_pin=buzzer,
        room_sound_active_high=_bool(env.get("AIU_ROOM_SOUND_ACTIVE_HIGH"), True),
        room_check_every=float(env.get("AIU_ROOM_CHECK_SECONDS", "300")), room_empty_after=float(env.get("AIU_ROOM_EMPTY_SECONDS", "300")),
        room_warn=float(env.get("AIU_ROOM_WARN_SECONDS", "60")),
        live_view=env.get("AIU_LIVE_VIEW", "on").strip().lower() not in ("off", "0", "false", "no"),
    )
