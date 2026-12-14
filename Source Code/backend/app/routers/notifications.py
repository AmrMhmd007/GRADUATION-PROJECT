"""Live notifications for the admin dashboard (toasts + optional sound), so nobody has to open a screen to find out
what happened. Polled every few seconds with the last ids seen; the first call (no ids) only returns the current
ids, never old events. Built from existing records (Alert rows and audit entries): nothing new is stored."""
import datetime
from typing import Optional

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import models, security
from ..database import get_db

router = APIRouter(prefix="/api/admin/notifications", tags=["notifications"])

ALERT_TEXT = {
    "access_requested": ("{who} is asking to enter {door}", "warn"),
    "student_waiting": ("A student is waiting at {door}: the lecturer has not opened the lecture", "warn"),
    "tamper": ("Tamper alarm at {door}", "bad"), "forced": ("{door} was forced open", "bad"),
    "offline": ("{door} went offline", "bad"), "propped_open": ("{door} has been left open", "warn"),
    "access_denied": ("Access denied at {door}", "warn"), "device_failed": ("A device failed at {door}", "bad"),
    "high_power_empty_room": ("High power use in an empty room ({door})", "warn"),
    "unexpected_occupancy": ("Unexpected presence at {door}", "warn"),
}
EVENT_TEXT = {
    "enrollment_request": ("{label}: course registration request", "info"),
    "timetable_request": ("{label}: timetable change request", "info"),
    "grant": ("{label}: door opened", "ok"),
    "remote_entry_approved": ("Entry approved: {label}", "ok"),
    "remote_entry_rejected": ("Entry rejected: {label}", "warn"),
    "emergency_override_revoke": ("Emergency override ended: {label}", "info"),
    "activation": ("{label}: account activated", "ok"),
    "password_reset_request": ("{label}: asked for a password reset", "warn"),
}


def _is_alert_for_admin(a: models.Alert) -> bool:
    return not a.resolved


@router.get("")
def notifications(after_alert: Optional[int] = None, after_log: Optional[int] = None,
                  db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    last_alert = db.query(models.Alert.alert_id).order_by(models.Alert.alert_id.desc()).limit(1).scalar() or 0
    last_log = db.query(models.AuditLog.log_id).order_by(models.AuditLog.log_id.desc()).limit(1).scalar() or 0
    out = {"latest_alert_id": last_alert, "latest_log_id": last_log, "items": []}
    if after_alert is None or after_log is None:        # first call: just learn where "now" is
        return out
    restricted = security.is_scope_restricted(admin, db)
    items = []
    if not restricted:
        for a in (db.query(models.Alert).filter(models.Alert.alert_id > after_alert).order_by(models.Alert.alert_id).limit(20)):
            text, tone = ALERT_TEXT.get(a.type, ("{door}: " + a.type.replace("_", " "), "warn"))
            who = a.requester.name if getattr(a, "requester", None) is not None else "Someone"
            items.append({"id": f"a{a.alert_id}", "tone": "bad" if a.severity == "CRITICAL" else tone,
                          "message": text.format(who=who, door=a.door.name if a.door else "a room"), "at": a.alert_time})
    for e in (db.query(models.AuditLog).filter(models.AuditLog.log_id > after_log).order_by(models.AuditLog.log_id).limit(30)):
        spec = EVENT_TEXT.get(e.action)
        if not spec or (restricted and e.actor_user_id != admin.user_id):
            continue
        if e.action == "grant" and e.actor_user_id == admin.user_id:
            continue
        items.append({"id": f"l{e.log_id}", "tone": spec[1], "message": spec[0].format(label=e.resource_label or e.actor_email or "Someone"),
                      "at": e.timestamp})
    out["items"] = items[-25:]
    return out



live_router = APIRouter(tags=["live"])


@live_router.get("/api/admin/live")
def live_now(db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    """What is happening right now: open lectures (room, lecturer, attendance count) and which rooms have people in them."""
    now = datetime.datetime.utcnow()
    out = []
    for ss in (db.query(models.LectureSession).filter(models.LectureSession.status == "open",
                                                      models.LectureSession.ends_at > now - datetime.timedelta(hours=1))
               .order_by(models.LectureSession.opened_at.desc()).all()):
        recs = db.query(models.AttendanceRecord).filter(models.AttendanceRecord.session_id == ss.session_id).all()
        out.append({"session_id": ss.session_id, "room": ss.door.name if ss.door else "", "room_code": ss.door.code if ss.door else "",
                    "course_code": ss.course.code if ss.course else "", "course_name": ss.course.name if ss.course else "",
                    "lecturer": ss.opener.name if ss.opener else "", "started_at": ss.opened_at, "ends_at": ss.ends_at,
                    "present": sum(1 for r in recs if r.status == "present"), "late": sum(1 for r in recs if r.status == "late"),
                    "room_occupied": bool(ss.door.occupied) if ss.door else None})
    open_rooms = {x["room_code"] for x in out}
    rooms = [{"door_id": d.door_id, "name": d.name, "code": d.code, "online": bool(d.online), "locked": bool(d.locked),
              "occupied": bool(d.occupied), "lecture": d.code in open_rooms,
              "pending_command": d.pending_command, "lock_state_at": d.lock_state_at}
             for d in db.query(models.Door).order_by(models.Door.name).all()]
    return {"at": now, "sessions": out, "rooms": rooms}
