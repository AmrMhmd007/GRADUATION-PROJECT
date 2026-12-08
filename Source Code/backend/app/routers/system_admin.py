"""System health summary and database backup (admin only). The backup is a consistent SQLite copy; it needs the
signed-in admin's e-mail + password because the file contains every account's (hashed) credentials."""
import datetime
import os
import sqlite3
import tempfile

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import func, text
from sqlalchemy.orm import Session

from .. import models, security
from ..config import settings
from ..database import engine, get_db
from ..services import audit_service

router = APIRouter(prefix="/api/admin", tags=["system"])
BACKUP_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "backups")


def _last_backup():
    try:
        files = [os.path.join(BACKUP_DIR, f) for f in os.listdir(BACKUP_DIR) if f.endswith(".db")]
        return datetime.datetime.utcfromtimestamp(max(os.path.getmtime(f) for f in files)) if files else None
    except OSError:
        return None


@router.get("/health")
def health(db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    checks = []

    def add(key, label, ok, detail):
        checks.append({"key": key, "label": label, "status": "ok" if ok is True else ("warn" if ok is None else "bad"), "detail": detail})

    try:
        db.execute(text("SELECT 1"))
        add("db", "Database", True, f"{engine.dialect.name} reachable")
    except Exception as e:  # noqa: BLE001
        add("db", "Database", False, str(e)[:120])
    roles = dict(db.query(models.User.role, func.count(models.User.user_id)).group_by(models.User.role).all())
    add("accounts", "Accounts", True, ", ".join(f"{n} {r}" for r, n in sorted(roles.items())) or "no accounts yet")
    not_active = db.query(func.count(models.User.user_id)).filter(models.User.must_change_password.is_(True),
                                                                   models.User.role != "admin").scalar() or 0
    add("activation", "Accounts waiting to activate", True if not_active == 0 else None, f"{not_active} not activated yet")
    doors = db.query(func.count(models.Door.door_id)).scalar() or 0
    add("doors", "Doors / rooms", True if doors else None, f"{doors} configured" if doors else "none yet — import the timetable")
    mqtt_off = bool(getattr(settings, "DISABLE_MQTT", False))
    add("mqtt", "MQTT (hardware messages)", None if mqtt_off else True, "disabled (DISABLE_MQTT=true)" if mqtt_off else "enabled")
    last = _last_backup()
    if last is None:
        add("backup", "Last backup", None, "no backup taken yet")
    else:
        days = (datetime.datetime.utcnow() - last).days
        add("backup", "Last backup", True if days < 7 else None, f"{last:%Y-%m-%d %H:%M} UTC ({days} day(s) ago)")
    keys_ok = not any("JWT_SECRET" in w for w in __import__("app.config", fromlist=["x"]).insecure_configuration_warnings())
    add("secrets", "Security keys", True if keys_ok else None, "set" if keys_ok else "default JWT secret in use — set a strong one before sharing")
    return {"checked_at": datetime.datetime.utcnow().isoformat(), "checks": checks}


class BackupIn(BaseModel):
    email: str
    password: str


@router.post("/backup")
def backup(p: BackupIn, db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    if security.is_scope_restricted(admin, db):
        raise HTTPException(403, "Only an unrestricted admin can download a backup")
    if engine.dialect.name != "sqlite":
        raise HTTPException(400, "Automatic backup is only available for SQLite; use pg_dump for PostgreSQL")
    security.require_reauth(db, admin, p.email, p.password)
    os.makedirs(BACKUP_DIR, exist_ok=True)
    name = f"access_control-{datetime.datetime.utcnow():%Y%m%d-%H%M%S}.db"
    path = os.path.join(BACKUP_DIR, name)
    src = engine.raw_connection()
    try:
        dst = sqlite3.connect(path)
        try:
            src.driver_connection.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    audit_service.log(db, actor=admin, action="export", resource_type="backup", resource_label=name, description="database backup downloaded")
    return FileResponse(path, media_type="application/octet-stream", filename=name)


@router.get("/history")
def history(resource_type: str, resource_id: int, db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    """Recorded actions about one record (and, for a person, the actions they performed), newest first."""
    q = db.query(models.AuditLog).filter(
        ((models.AuditLog.resource_type == resource_type) & (models.AuditLog.resource_id == resource_id))
        | ((models.AuditLog.actor_user_id == resource_id) if resource_type in ("user", "admin", "student") else False))
    rows = q.order_by(models.AuditLog.timestamp.desc()).limit(50).all()
    return [{"when": r.timestamp.isoformat(), "who": r.actor_email, "action": r.action, "what": r.resource_label,
             "result": r.result, "note": r.description} for r in rows]
