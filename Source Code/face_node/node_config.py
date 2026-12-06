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
    lock_gpio_pin: int = 17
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
    return NodeConfig(
        backend_url=url, door_code=door, node_id=env.get("AIU_NODE_ID", f"face-door-{door}").strip(), node_key=key,
        camera=camera, camera_index=int(env.get("AIU_CAMERA_INDEX", "0")), camera_file=env.get("AIU_CAMERA_FILE", ""),
        liveness_mode=live, lock_driver=lock, lock_gpio_pin=int(env.get("AIU_LOCK_GPIO_PIN", "17")),
        lock_active_high=_bool(env.get("AIU_LOCK_ACTIVE_HIGH"), True), unlock_seconds=unlock, admin_unlock_seconds=float(env.get("AIU_ADMIN_UNLOCK_SECONDS", "120")),
        request_timeout=float(env.get("AIU_REQUEST_TIMEOUT", "5")), cooldown_seconds=float(env.get("AIU_COOLDOWN_SECONDS", "3")),
        require_https=require_https, min_quality=float(env.get("AIU_MIN_QUALITY", "0.4")),
        template_cache=env.get("AIU_TEMPLATE_CACHE", "/var/lib/aiu-face-node/templates.enc"), sync_seconds=float(env.get("AIU_SYNC_SECONDS", "15")),
        profile_dir=env.get("AIU_PROFILE_DIR", "/var/lib/aiu-face-node/profiles"),
        live_view=env.get("AIU_LIVE_VIEW", "on").strip().lower() not in ("off", "0", "false", "no"),
    )
