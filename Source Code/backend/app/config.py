import os
from pathlib import Path

# Minimal .env loader so the project doesn't need an extra dependency.
def _load_dotenv():
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip())

_load_dotenv()


class Settings:
    DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite:///./access_control.db")

    JWT_SECRET: str = os.getenv("JWT_SECRET", "dev-only-secret-change-me")
    JWT_ALGORITHM: str = os.getenv("JWT_ALGORITHM", "HS256")
    JWT_EXPIRE_MINUTES: int = int(os.getenv("JWT_EXPIRE_MINUTES", "60"))

    MQTT_BROKER_HOST: str = os.getenv("MQTT_BROKER_HOST", "localhost")
    MQTT_BROKER_PORT: int = int(os.getenv("MQTT_BROKER_PORT", "1883"))
    MQTT_USE_TLS: bool = os.getenv("MQTT_USE_TLS", "false").lower() == "true"
    MQTT_USERNAME: str = os.getenv("MQTT_USERNAME", "")
    MQTT_PASSWORD: str = os.getenv("MQTT_PASSWORD", "")

    # Face-based door access. Backend is authoritative: these only tune the
    # verifier; none of them can turn a failure into a grant.
    FACE_MATCH_THRESHOLD: float = float(os.getenv("FACE_MATCH_THRESHOLD", "0.80"))   # cosine similarity
    FACE_AMBIGUITY_MARGIN: float = float(os.getenv("FACE_AMBIGUITY_MARGIN", "0.05"))
    FACE_MIN_QUALITY: float = float(os.getenv("FACE_MIN_QUALITY", "0.5"))                     # enrollment photo
    ATTENDANCE_LATE_MINUTES: int = int(os.getenv("ATTENDANCE_LATE_MINUTES", "15"))   # arrival after this = "late"
    FACE_DOOR_MIN_QUALITY: float = float(os.getenv("FACE_DOOR_MIN_QUALITY", "0.35"))           # at the door: tolerant of lighting/angle
    FACE_REQUIRE_LIVENESS: bool = os.getenv("FACE_REQUIRE_LIVENESS", "true").lower() == "true"
    # Shared secret a door/enrollment Pi sends as X-Node-Key over HTTP. Empty
    # = the HTTP node endpoints are disabled (403), never open.
    FACE_NODE_API_KEY: str = os.getenv("FACE_NODE_API_KEY", "")
    # Live camera relay for the admin Door Monitor (frames only while an admin watches; in memory). false = kill switch.
    DOOR_LIVE_VIEW_ENABLED: bool = os.getenv("DOOR_LIVE_VIEW_ENABLED", "true").lower() in ("1", "true", "yes", "on")
    # Which adapter produces embeddings. "none" = no embedding provider is
    # installed; the UI reports enrollment capture as UNAVAILABLE.
    FACE_EMBEDDING_PROVIDER: str = os.getenv("FACE_EMBEDDING_PROVIDER", "none")   # none | dlib
    # Server-side REAL enrollment (image upload -> embedding). The image is
    # processed in memory and discarded; only the embedding is stored.
    FACE_ENROLL_MAX_IMAGE_BYTES: int = int(os.getenv("FACE_ENROLL_MAX_IMAGE_BYTES", str(4 * 1024 * 1024)))
    FACE_ENROLL_MAX_PIXELS: int = int(os.getenv("FACE_ENROLL_MAX_PIXELS", str(25_000_000)))
    FACE_ENROLL_JITTERS: int = int(os.getenv("FACE_ENROLL_JITTERS", "3"))
    FACE_ENROLL_MAX_ATTEMPTS_PER_HOUR: int = int(os.getenv("FACE_ENROLL_MAX_ATTEMPTS_PER_HOUR", "10"))
    FACE_CONSENT_VERSION: str = os.getenv("FACE_CONSENT_VERSION", "2026-11-v2")
    # Keep ONE (downscaled, encrypted) enrollment photo per person for their door profile. Off by default;
    # the consent text (v2) tells the user. Never applies to door-time images (those are never captured).
    FACE_STORE_ENROLLMENT_PHOTO: bool = os.getenv("FACE_STORE_ENROLLMENT_PHOTO", "false").lower() == "true"
    FACE_PROFILE_DIR: str = os.getenv("FACE_PROFILE_DIR", "data/face_profiles")
    # Model-specific matching (the global FACE_MATCH_THRESHOLD above keeps
    # governing SIMULATED/legacy templates). dlib's 128-d vectors are not
    # centred, so impostor cosine similarity is already ~0.85-0.90; the
    # published dlib same-person cut-off (euclidean 0.6 on raw vectors) is
    # about cosine 0.91. 0.92 (about euclidean 0.55 raw) sits just above that cut-off
    # (it was 0.94, which rejected the same person under different lighting); impostors are ~0.85-0.90. CALIBRATE on real campus captures
    # (scripts/face_calibrate.py) before relying on it.
    # True keeps the pre-existing behaviour (SIMULATED templates, used by demos/tests, can
    # match at a door). Set to false in any real deployment.
    FACE_ALLOW_SIMULATED_AT_DOOR: bool = os.getenv("FACE_ALLOW_SIMULATED_AT_DOOR", "true").lower() == "true"
    FACE_DLIB_MATCH_THRESHOLD: float = float(os.getenv("FACE_DLIB_MATCH_THRESHOLD", "0.92"))
    FACE_DLIB_AMBIGUITY_MARGIN: float = float(os.getenv("FACE_DLIB_AMBIGUITY_MARGIN", "0.02"))

    # Device monitoring thresholds (seconds / watts).
    DEVICE_TELEMETRY_STALE_AFTER_SECONDS: int = int(os.getenv("DEVICE_TELEMETRY_STALE_AFTER_SECONDS", "300"))
    DEVICE_COMMAND_RESPONSE_SECONDS: int = int(os.getenv("DEVICE_COMMAND_RESPONSE_SECONDS", "60"))
    DEVICE_OFF_POWER_THRESHOLD_WATTS: float = float(os.getenv("DEVICE_OFF_POWER_THRESHOLD_WATTS", "5"))
    DEVICE_ON_MIN_FRACTION_OF_RATED: float = float(os.getenv("DEVICE_ON_MIN_FRACTION_OF_RATED", "0.05"))
    MAINTENANCE_FAULT_THRESHOLD: int = int(os.getenv("MAINTENANCE_FAULT_THRESHOLD", "3"))
    MAINTENANCE_WINDOW_DAYS: int = int(os.getenv("MAINTENANCE_WINDOW_DAYS", "30"))
    HVAC_STALE_AFTER_SECONDS: int = int(os.getenv("HVAC_STALE_AFTER_SECONDS", "600"))
    OCCUPANCY_STALE_AFTER_SECONDS: int = int(os.getenv("OCCUPANCY_STALE_AFTER_SECONDS", "180"))

    # Comma-separated list of origins allowed by CORS. "*" (the default, kept
    # for backward compatibility with local development) allows any origin;
    # set it to the real dashboard URL(s) for any shared or deployed instance.
    ALLOWED_ORIGINS: str = os.getenv("ALLOWED_ORIGINS", "*")

    # Time zone that recurring weekly access windows / timetables are written in (the campus wall clock,
    # including daylight saving). One-off windows and valid_from/valid_until stay absolute UTC instants.
    # A lecturer who is in a room's timetable may enter that room at any time between these campus-local hours
    # (not only during their own slot). Outside the hours an admin must let them in. Set both to "00:00"/"24:00" for always.
    LECTURER_ROOM_FROM: str = os.getenv("LECTURER_ROOM_FROM", "06:00")
    LECTURER_ROOM_TO: str = os.getenv("LECTURER_ROOM_TO", "23:00")
    CAMPUS_TIMEZONE: str = os.getenv("CAMPUS_TIMEZONE", "Africa/Cairo")

    DISABLE_MQTT: bool = os.getenv("DISABLE_MQTT", "false").lower() == "true"

    # Phase 1B - per-device MQTT message authentication (HMAC-SHA256).
    #   off      - no inspection at all (pre-Phase-1B behaviour)
    #   warn     - DEFAULT. Verify and record security events, but process
    #              messages exactly as before; grants nothing new.
    #   enforce  - NOT enabled by default. Drops any message that is not a
    #              fully verified, authorized device message.
    # An unrecognised value falls back to "warn" (never silently to enforce).
    MQTT_AUTH_MODE: str = os.getenv("MQTT_AUTH_MODE", "warn").strip().lower()
    MQTT_AUTH_MAX_SKEW_SECONDS: int = int(os.getenv("MQTT_AUTH_MAX_SKEW_SECONDS", "120"))
    # Per-source throttle for repetitive security events (e.g. legacy unsigned).
    MQTT_AUTH_EVENT_THROTTLE_SECONDS: int = int(os.getenv("MQTT_AUTH_EVENT_THROTTLE_SECONDS", "300"))

    # Phase 5: at-rest encryption for credential data (card UIDs). Must be a
    # Fernet key (32 url-safe base64 bytes) — generate with:
    #   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    # A dev-only fallback is generated at import time if unset, so local
    # runs and tests don't require touching .env — but every real
    # deployment MUST set a real, persisted key, or previously encrypted
    # data becomes unreadable the moment the process restarts.
    CREDENTIAL_ENCRYPTION_KEY: str = os.getenv("CREDENTIAL_ENCRYPTION_KEY", "")

    # HMAC key for the blind index used to look up credentials by UID
    # without decrypting every row. Must also be stable across restarts.
    CREDENTIAL_INDEX_KEY: str = os.getenv("CREDENTIAL_INDEX_KEY", "")

    LOGIN_MAX_ATTEMPTS: int = int(os.getenv("LOGIN_MAX_ATTEMPTS", "5"))
    LOGIN_LOCKOUT_SECONDS: int = int(os.getenv("LOGIN_LOCKOUT_SECONDS", "300"))

    # Phase 7 (full system testing) — found during integration testing: a
    # door's `online` flag was only ever set False by an explicit "offline"
    # status message (either the node's own MQTT last-will, or the gateway
    # explicitly publishing it after missed polls). A gateway process that
    # dies outright — killed, crashed, host power loss — never gets to
    # publish anything for the RS-485 nodes it was relaying, so those doors
    # stayed "online" in the DB forever. This is a transport-agnostic fix:
    # a periodic sweep marks any door stale (online -> offline) if it hasn't
    # been heard from in DOOR_STALE_AFTER_SECONDS, regardless of whether it
    # talks directly or through a gateway. See app/services/staleness_watchdog.py.
    DOOR_STALE_AFTER_SECONDS: int = int(os.getenv("DOOR_STALE_AFTER_SECONDS", "30"))
    # How long an admin Lock/Unlock may wait for the node's confirmation before it is reported as not confirmed.
    DOOR_COMMAND_TIMEOUT_SECONDS: int = int(os.getenv("DOOR_COMMAND_TIMEOUT_SECONDS", "20"))
    DOOR_STALENESS_CHECK_INTERVAL_SECONDS: int = int(os.getenv("DOOR_STALENESS_CHECK_INTERVAL_SECONDS", "10"))

    # Energy/occupancy feature (see app/services/energy_service.py). No
    # current-sensor hardware exists yet, so current_amps for the AC/plugs is
    # simulated at this interval — real hardware would just publish over MQTT
    # instead, same as the door/plug status topics already do, and this loop
    # would simply have nothing left to simulate.
    ENERGY_SIM_INTERVAL_SECONDS: int = int(os.getenv("ENERGY_SIM_INTERVAL_SECONDS", "20"))
    # A device drawing at or above this many watts counts as "high power" for
    # the empty-room alert (an AC unit or a kettle/heater on a plug, not a
    # phone charger).
    HIGH_POWER_WATTS_THRESHOLD: float = float(os.getenv("HIGH_POWER_WATTS_THRESHOLD", "300"))
    # How often the checkout-time clock is checked. A minute is plenty since
    # checkout_time itself only has minute resolution ("HH:MM").
    CHECKOUT_CHECK_INTERVAL_SECONDS: int = int(os.getenv("CHECKOUT_CHECK_INTERVAL_SECONDS", "30"))
    # Fallback used the very first time the backend runs, before an admin has
    # ever saved a checkout time from the dashboard (see SystemSetting).
    DEFAULT_CHECKOUT_TIME: str = os.getenv("DEFAULT_CHECKOUT_TIME", "18:00")

    # Smart Building automation engine (see app/services/automation_engine.py).
    # How often the SENSE->ANALYZE->VERIFY->DECIDE->ACT->MONITOR pass runs
    # across every zone.
    AUTOMATION_INTERVAL_SECONDS: int = int(os.getenv("AUTOMATION_INTERVAL_SECONDS", "30"))
    # A sensor (or a Door's own occupancy field) that hasn't reported within
    # this many seconds is never trusted — treated as no signal at all
    # rather than as "confirms empty." This is the fail-safe backbone: a
    # dead sensor can never cause a shutdown.
    SENSOR_STALE_AFTER_SECONDS: int = int(os.getenv("SENSOR_STALE_AFTER_SECONDS", "120"))
    # A granted RFID/card access event at a zone's door counts as a positive
    # occupancy signal for this long afterward, even with no dedicated
    # occupancy sensor confirming it yet.
    RFID_OCCUPANCY_WINDOW_SECONDS: int = int(os.getenv("RFID_OCCUPANCY_WINDOW_SECONDS", "900"))
    # Used only when a zone has no ZoneSchedule row at all yet (schedule
    # state comes back UNKNOWN, so this number is never actually applied to
    # a real verification countdown — it's just a sane default to display).
    DEFAULT_VERIFICATION_MINUTES: int = int(os.getenv("DEFAULT_VERIFICATION_MINUTES", "5"))

    # Phase 2 (MQTT redesign, see services/mqtt_service.py): this project is
    # single-tenant (one deployment = one university), so university_id in
    # the new topic hierarchy is a fixed slug rather than a database row —
    # there is no University table, only Building. Change this per real
    # deployment; it only has to be unique enough to not collide with another
    # campus sharing the same broker.
    MQTT_UNIVERSITY_ID: str = os.getenv("MQTT_UNIVERSITY_ID", "aiu")

    # Phase 3 (confidence-scored occupancy fusion, see
    # services/automation_engine.py's sense_zone_occupancy). Each occupancy
    # signal source gets a reliability weight in [0, 1] used to turn "how
    # many fresh signals agree, and how reliable are they" into one
    # occupancy_confidence number — never a random or guessed figure.
    #
    # These defaults are reasoned starting points, NOT measured/certified
    # sensor accuracy figures (no real occupancy hardware has been tested on
    # this project yet — see HARDWARE_INTEGRATION.md): a dedicated mmWave or
    # ESP32-fused presence sensor is generally more reliable than a basic PIR,
    # and an RFID grant or a door reed switch only implies presence
    # indirectly (someone could badge in and immediately leave), so they're
    # weighted lower. Override via OCCUPANCY_SOURCE_WEIGHTS_JSON (a JSON
    # object merged over these defaults, e.g. '{"sensor_pir": 0.7}') once
    # real hardware gives grounds to tune specific numbers — nothing here is
    # hardcoded into the engine itself.
    OCCUPANCY_SOURCE_WEIGHTS: dict = {
        "door_sensor": 0.6,
        "rfid_grant": 0.5,
        "sensor_pir": 0.8,
        "sensor_mmwave": 0.9,
        "sensor_esp32": 0.85,
        "sensor_door_event": 0.4,
        "sensor_rfid_event": 0.5,
        "sensor_other": 0.3,
    }
    _weights_override = os.getenv("OCCUPANCY_SOURCE_WEIGHTS_JSON", "")
    if _weights_override:
        import json as _json
        try:
            OCCUPANCY_SOURCE_WEIGHTS = {**OCCUPANCY_SOURCE_WEIGHTS, **_json.loads(_weights_override)}
        except ValueError:
            pass  # malformed override — keep defaults rather than crash startup


    # Phase 5 (hardware health, see services/hardware_health_service.py). A
    # node that hasn't sent a heartbeat within this window is marked
    # OFFLINE by the periodic sweep — the same staleness-watchdog pattern
    # already used for Door.online.
    HARDWARE_HEALTH_STALE_AFTER_SECONDS: int = int(os.getenv("HARDWARE_HEALTH_STALE_AFTER_SECONDS", "120"))
    HARDWARE_HEALTH_CHECK_INTERVAL_SECONDS: int = int(os.getenv("HARDWARE_HEALTH_CHECK_INTERVAL_SECONDS", "30"))

    # Feature #7 (access anomaly indicators, see
    # services/anomaly_detection_service.py). All deterministic thresholds —
    # no scoring model, no randomness. How far back a report looks by
    # default when no ?since_days= is given.
    ANOMALY_DEFAULT_LOOKBACK_DAYS: int = int(os.getenv("ANOMALY_DEFAULT_LOOKBACK_DAYS", "30"))
    # "Repeated denied attempts": this many denied events at the same door
    # within this many minutes of each other is flagged as one indicator.
    ANOMALY_DENIED_BURST_THRESHOLD: int = int(os.getenv("ANOMALY_DENIED_BURST_THRESHOLD", "3"))
    ANOMALY_DENIED_BURST_WINDOW_MINUTES: int = int(os.getenv("ANOMALY_DENIED_BURST_WINDOW_MINUTES", "15"))
    # "Repeated attempts in a short window": same idea but counts ALL
    # attempts (granted+denied) at one door — a much tighter window, since
    # this is meant to catch rapid repeat/probing behavior rather than a
    # slower pattern of separate denied tries.
    ANOMALY_RAPID_BURST_THRESHOLD: int = int(os.getenv("ANOMALY_RAPID_BURST_THRESHOLD", "5"))
    ANOMALY_RAPID_BURST_WINDOW_MINUTES: int = int(os.getenv("ANOMALY_RAPID_BURST_WINDOW_MINUTES", "5"))
    # "Unusual access time": events outside this UTC hour range are flagged
    # as unusual timing — informational only, not a claim of wrongdoing.
    ANOMALY_UNUSUAL_HOUR_START_UTC: int = int(os.getenv("ANOMALY_UNUSUAL_HOUR_START_UTC", "6"))
    ANOMALY_UNUSUAL_HOUR_END_UTC: int = int(os.getenv("ANOMALY_UNUSUAL_HOUR_END_UTC", "22"))
    # How long after a temporary AccessWindow's end_at an access attempt at
    # that same door still counts as "after expiration" for that rule,
    # rather than being treated as unrelated to the old grant.
    ANOMALY_POST_EXPIRY_FOLLOWUP_HOURS: int = int(os.getenv("ANOMALY_POST_EXPIRY_FOLLOWUP_HOURS", "24"))

    # Feature #8 (emergency access/override, see
    # services/emergency_override_service.py). A time-bounded, reasoned,
    # audited alternative to the plain instant lock/unlock in
    # routers/doors.py::override_door — this is what enforces "never
    # silently create permanent access": every override MUST have an
    # expiration no further out than this many minutes.
    EMERGENCY_OVERRIDE_MAX_DURATION_MINUTES: int = int(os.getenv("EMERGENCY_OVERRIDE_MAX_DURATION_MINUTES", "240"))
    # How often the background sweep checks for overrides whose expires_at
    # has passed, so it can revert the door and close out the audit trail —
    # same periodic-sweep shape as staleness_watchdog/energy_service's
    # checkout sweep.
    EMERGENCY_OVERRIDE_SWEEP_INTERVAL_SECONDS: int = int(os.getenv("EMERGENCY_OVERRIDE_SWEEP_INTERVAL_SECONDS", "15"))


settings = Settings()


DEV_JWT_SECRET = "dev-only-secret-change-me"


def allowed_origins_list() -> list[str]:
    """Parsed ALLOWED_ORIGINS (an empty value falls back to "*")."""
    origins = [o.strip() for o in settings.ALLOWED_ORIGINS.split(",") if o.strip()]
    return origins or ["*"]


def insecure_configuration_warnings() -> list[str]:
    """Human-readable warnings for settings that are fine for local development
    but unsafe for a shared or deployed instance. Never includes secret values."""
    warnings = []
    if settings.JWT_SECRET == DEV_JWT_SECRET:
        warnings.append("JWT_SECRET is the built-in development default; set a strong secret in .env.")
    if allowed_origins_list() == ["*"]:
        warnings.append("CORS allows any origin (ALLOWED_ORIGINS=*); restrict it to the dashboard URL when deploying.")
    if not os.getenv("CREDENTIAL_ENCRYPTION_KEY"):
        warnings.append("CREDENTIAL_ENCRYPTION_KEY is unset: a temporary key is generated each start, so stored encrypted credentials will not survive a restart.")
    if not os.getenv("CREDENTIAL_INDEX_KEY"):
        warnings.append("CREDENTIAL_INDEX_KEY is unset: the card-UID lookup index uses a development key, and changing it later breaks credential lookups.")
    problem = encryption_key_problem()
    if problem:
        warnings.append(problem)
    if (settings.MQTT_AUTH_MODE or "") not in ("off", "warn", "enforce"):
        warnings.append("MQTT_AUTH_MODE is not one of off/warn/enforce; 'warn' is being used.")
    elif settings.MQTT_AUTH_MODE == "off":
        warnings.append("MQTT_AUTH_MODE=off: device message authentication is not being checked at all.")
    return warnings


def encryption_key_problem() -> str | None:
    """None if CREDENTIAL_ENCRYPTION_KEY is unset (development fallback) or a
    valid Fernet key; otherwise a message that never contains the key itself."""
    key = settings.CREDENTIAL_ENCRYPTION_KEY
    if not key:
        return None
    try:
        from cryptography.fernet import Fernet
        Fernet(key.encode())
    except (ValueError, TypeError):
        return ("CREDENTIAL_ENCRYPTION_KEY is set but is not a valid Fernet key (it must be 32 url-safe "
                "base64-encoded bytes); see Documents/CONFIGURATION.md for how to generate one.")
    return None
