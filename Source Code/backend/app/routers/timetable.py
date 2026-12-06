"""Weekly timetable per staff member (Doctor/TA): one save creates all the recurring access windows.

A timetable row is exactly an AccessWindow (recurring weekly, one door, day, start-end in CAMPUS_TIMEZONE),
tagged reason="Timetable" so the editor can replace the whole timetable atomically without touching the
manual/temporary windows an admin added elsewhere. Authorization is unchanged: the same
evaluate_door_authorization / AdminScope checks as every other access window. No permanent
DoorAssignment is created: access exists only inside the listed times.
"""
import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import models, security
from ..config import settings
from ..database import get_db
from ..services import audit_service

router = APIRouter(tags=["timetable"])

TIMETABLE_TAG = "Timetable"
MAX_ENTRIES = 80


class TimetableEntry(BaseModel):
    door_id: int
    day_of_week: int = Field(ge=0, le=6)          # 0 = Monday
    start_time: datetime.time
    end_time: datetime.time
    course_id: Optional[int] = None


class TimetableIn(BaseModel):
    entries: List[TimetableEntry] = Field(max_length=MAX_ENTRIES)
    valid_from: Optional[datetime.datetime] = None     # UTC instants, e.g. semester start/end
    valid_until: Optional[datetime.datetime] = None


def _staff(db: Session, user_id: int, admin: models.User) -> models.User:
    staff = db.get(models.User, user_id)
    if not staff:
        raise HTTPException(status_code=404, detail="User not found")
    if staff.role not in ("doctor", "instructor"):
        raise HTTPException(status_code=400, detail="Timetables are for Doctors/TAs (staff)")
    security.require_staff_access(staff, admin, db)
    return staff


def _rows(db: Session, user_id: int):
    return (db.query(models.AccessWindow)
            .filter(models.AccessWindow.user_id == user_id, models.AccessWindow.recurring.is_(True),
                    models.AccessWindow.reason == TIMETABLE_TAG)
            .order_by(models.AccessWindow.day_of_week, models.AccessWindow.start_time).all())


def _permanent(db, user_id):
    """Permanent door assignments override any timetable (the person can open that door at ANY time)."""
    out = []
    for a in db.query(models.DoorAssignment).filter(models.DoorAssignment.instructor_id == user_id).all():
        out.append({"assignment_id": a.assignment_id, "door_id": a.door_id, "door_code": a.door.code if a.door else None,
                    "door_name": a.door.name if a.door else None})
    return out


def _out(rows, permanent=()):
    return {
        "permanent_access": list(permanent),
        "timezone": settings.CAMPUS_TIMEZONE,
        "entries": [{"access_window_id": w.access_window_id, "door_id": w.door_id, "door_code": w.door_code,
                     "door_name": w.door_name, "day_of_week": w.day_of_week,
                     "start_time": w.start_time.strftime("%H:%M"), "end_time": w.end_time.strftime("%H:%M"),
                     "course_id": w.course_id, "course_code": w.course_code} for w in rows],
        "valid_from": rows[0].valid_from.isoformat() if rows and rows[0].valid_from else None,
        "valid_until": rows[0].valid_until.isoformat() if rows and rows[0].valid_until else None,
    }


@router.get("/api/staff/{user_id}/timetable")
def get_timetable(user_id: int, db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    _staff(db, user_id, admin)
    return _out(_rows(db, user_id), _permanent(db, user_id))


def validate_timetable(db: Session, payload: "TimetableIn") -> None:
    """Raises HTTPException (nothing written) when any row is invalid."""
    if payload.valid_from and payload.valid_until and payload.valid_until <= payload.valid_from:
        raise HTTPException(status_code=400, detail="valid_until must be after valid_from")
    seen = set()
    for i, e in enumerate(payload.entries, 1):
        if e.end_time <= e.start_time:
            raise HTTPException(status_code=400, detail=f"Row {i}: end time must be after start time")
        if not db.get(models.Door, e.door_id):
            raise HTTPException(status_code=404, detail=f"Row {i}: room/door not found")
        if e.course_id is not None and not db.get(models.Course, e.course_id):
            raise HTTPException(status_code=404, detail=f"Row {i}: course not found")
        key = (e.door_id, e.day_of_week, e.start_time, e.end_time)
        if key in seen:
            raise HTTPException(status_code=400, detail=f"Row {i}: duplicate of an earlier row")
        seen.add(key)


def apply_timetable(db: Session, staff: models.User, payload: "TimetableIn", admin: models.User, *, via: str = "") -> None:
    """Replaces the person's timetable windows with the validated rows (caller commits and audits)."""
    for old in _rows(db, staff.user_id):
        db.delete(old)
    for e in payload.entries:
        db.add(models.AccessWindow(door_id=e.door_id, user_id=staff.user_id, course_id=e.course_id, recurring=True,
                                   day_of_week=e.day_of_week, start_time=e.start_time, end_time=e.end_time,
                                   valid_from=payload.valid_from, valid_until=payload.valid_until,
                                   reason=TIMETABLE_TAG, created_by_id=admin.user_id))


@router.put("/api/staff/{user_id}/timetable")
def save_timetable(user_id: int, payload: TimetableIn, db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    """Replaces the staff member's whole timetable. All rows are validated first: nothing is written if any is invalid."""
    staff = _staff(db, user_id, admin)
    validate_timetable(db, payload)
    apply_timetable(db, staff, payload, admin)
    db.commit()
    audit_service.log(db, admin, "timetable_update", "access_window", resource_id=user_id, resource_label=staff.email,
                      description=f"Timetable for {staff.email} replaced: {len(payload.entries)} rows ({settings.CAMPUS_TIMEZONE})")
    return _out(_rows(db, user_id), _permanent(db, user_id))
