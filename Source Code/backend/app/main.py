import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from . import models
from .config import allowed_origins_list, insecure_configuration_warnings
from .database import Base, engine
from .routers import (
    auth, users, credentials, doors, schedules, alerts, faculties, buildings, password_resets,
    energy, zones, academic, access_windows, timetable, anomalies, emergency_overrides, command_center,
    audit_logs, investigations, search, face, occupancy, device_faults, rooms_intel, hvac, device_identities, door_monitor, timetable_requests, occupancy_intel, energy_intel, students, student_portal, course_schedule, inbox, admins, system_admin, attendance_extra, people, notifications,
)
from .services import (
    mqtt_service, staleness_watchdog, energy_service, automation_engine, hardware_health_service,
    emergency_override_service, device_monitor_service, attendance_service,
)

MEDIA_DIR = Path(__file__).resolve().parent.parent / "media"
MEDIA_DIR.mkdir(exist_ok=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    try:  # a missed `python migrate_students.py` must not break the timetable screens
        from sqlalchemy import inspect as _inspect, text as _text
        _cols = {c["name"] for c in _inspect(engine).get_columns("course_slots")}
        if "import_id" not in _cols:
            with engine.begin() as _c:
                _c.execute(_text("ALTER TABLE course_slots ADD COLUMN import_id INTEGER"))
    except Exception:
        logging.getLogger("app.config").warning("Could not check course_slots.import_id; run migrate_students.py")
    try:  # activation-code columns added later: self-heal like above
        _ucols = {c["name"] for c in _inspect(engine).get_columns("users")}
        for _n in ("activation_expires_at", "activation_sent_at"):
            if _n not in _ucols:
                with engine.begin() as _c:
                    _c.execute(_text(f"ALTER TABLE users ADD COLUMN {_n} DATETIME"))
    except Exception:
        logging.getLogger("app.config").warning("Could not check users activation columns")
    try:
        _ecols = {c["name"] for c in _inspect(engine).get_columns("student_enrollments")}
        if "decision_note" not in _ecols:
            with engine.begin() as _c:
                _c.execute(_text("ALTER TABLE student_enrollments ADD COLUMN decision_note VARCHAR(200)"))
    except Exception:
        logging.getLogger("app.config").warning("Could not check student_enrollments.decision_note")
    try:  # rooms: "online" is the default; maintenance = switched off by an admin on purpose
        _dcols = {c["name"] for c in _inspect(engine).get_columns("doors")}
        if "maintenance" not in _dcols:
            with engine.begin() as _c:
                _c.execute(_text("ALTER TABLE doors ADD COLUMN maintenance BOOLEAN DEFAULT 0"))
                _c.execute(_text("UPDATE doors SET online = 1 WHERE last_seen IS NULL"))   # never-connected rooms are not a "problem"
    except Exception:
        logging.getLogger("app.config").warning("Could not check doors.maintenance")
    try:  # admin lock/unlock waits for the node's confirmation (pending state)
        _dcols = {c["name"] for c in _inspect(engine).get_columns("doors")}
        for _n, _t in (("lock_state_at", "DATETIME"), ("pending_command", "VARCHAR(10)"), ("pending_since", "DATETIME"),
                       ("last_command", "VARCHAR(10)"), ("last_command_result", "VARCHAR(20)"), ("last_command_at", "DATETIME")):
            if _n not in _dcols:
                with engine.begin() as _c:
                    _c.execute(_text(f"ALTER TABLE doors ADD COLUMN {_n} {_t}"))
    except Exception:
        logging.getLogger("app.config").warning("Could not check doors pending-command columns")
    for _w in insecure_configuration_warnings():
        logging.getLogger("app.config").warning("Configuration: %s", _w)
    try:  # report-only; must never stop start-up, and never prints a secret
        from .database import SessionLocal
        from .services import device_auth_service
        _db = SessionLocal()
        try:
            _h = device_auth_service.secret_health(_db)
        finally:
            _db.close()
        if _h["undecryptable"]:
            logging.getLogger("app.config").warning(
                "Configuration: %d of %d active device identities have a secret that cannot be decrypted with "
                "the current CREDENTIAL_ENCRYPTION_KEY; those devices will fail authentication until it is "
                "restored or their secrets are rotated.", _h["undecryptable"], _h["active_identities"])
    except Exception:
        logging.getLogger("app.config").debug("device identity secret check skipped", exc_info=True)
    mqtt_service.start()
    staleness_watchdog.start()
    energy_service.start()
    automation_engine.start()
    hardware_health_service.start()
    emergency_override_service.start()
    device_monitor_service.start()
    attendance_service.start()
    yield
    attendance_service.stop()
    device_monitor_service.stop()
    emergency_override_service.stop()
    hardware_health_service.stop()
    automation_engine.stop()
    energy_service.stop()
    staleness_watchdog.stop()
    mqtt_service.stop()


app = FastAPI(
    title="Smart Building Access Control API",
    version="0.1.0",
    description="Phase 3 backend — matches the REST API spec in the Phase 1 System Design Document.",
    lifespan=lifespan,
)

# Dev-friendly CORS so the Phase 4 dashboard (a separate origin, e.g.
# localhost:5173) can call this API. Tighten allow_origins to the real
# deployed dashboard URL before going anywhere near production.
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins_list(),
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(users.router)
app.include_router(credentials.router)
app.include_router(doors.router)
app.include_router(schedules.router)
app.include_router(alerts.router)
app.include_router(faculties.router)
app.include_router(buildings.router)
app.include_router(password_resets.router)
app.include_router(energy.router)
app.include_router(zones.router)
app.include_router(academic.router)
app.include_router(access_windows.router)
app.include_router(timetable.router)
app.include_router(anomalies.router)
app.include_router(emergency_overrides.router)
app.include_router(command_center.router)
app.include_router(audit_logs.router)
app.include_router(investigations.router)
app.include_router(search.router)
app.include_router(face.router)
app.include_router(occupancy.router)
app.include_router(occupancy_intel.router)
app.include_router(energy_intel.router)
app.include_router(device_faults.router)
app.include_router(rooms_intel.router)
app.include_router(hvac.router)
app.include_router(device_identities.router)
app.include_router(door_monitor.router)
app.include_router(timetable_requests.router)
app.include_router(students.router)
app.include_router(student_portal.router)
app.include_router(inbox.router)
app.include_router(admins.router)
app.include_router(system_admin.router)
app.include_router(attendance_extra.router)
app.include_router(people.router)
app.include_router(notifications.router)
app.include_router(notifications.live_router)
app.include_router(course_schedule.router)

app.mount("/media", StaticFiles(directory=str(MEDIA_DIR)), name="media")


@app.get("/health")
def health():
    return {"status": "ok"}
