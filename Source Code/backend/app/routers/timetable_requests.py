"""Doctors/TAs propose their own weekly timetable; an admin approves it (then it becomes their door access)."""
import datetime
import json
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import models, security
from ..config import settings
from ..database import get_db
from ..services import audit_service
from .timetable import TimetableIn, TimetableEntry, _out, _permanent, _rows, apply_timetable, validate_timetable

router = APIRouter(tags=["timetable-requests"])
STAFF_ROLES = ("doctor", "instructor")


class RequestIn(BaseModel):
    entries: List[TimetableEntry] = Field(max_length=80)
    note: Optional[str] = Field(default=None, max_length=300)
    valid_from: Optional[datetime.datetime] = None
    valid_until: Optional[datetime.datetime] = None


class DecisionIn(BaseModel):
    note: Optional[str] = Field(default=None, max_length=300)


def require_staff(user: models.User = Depends(security.get_current_user)) -> models.User:
    if user.role not in STAFF_ROLES:
        raise HTTPException(status_code=403, detail="Doctors/TAs only")
    return user


def _view(db: Session, r: models.TimetableRequest) -> dict:
    entries = []
    for e in json.loads(r.entries_json):
        d = db.get(models.Door, e["door_id"])
        c = db.get(models.Course, e["course_id"]) if e.get("course_id") else None
        entries.append({**e, "door_code": d.code if d else None, "door_name": d.name if d else None,
                        "course_code": c.code if c else None})
    return {"request_id": r.request_id, "user_id": r.user_id, "user_name": r.user.name if r.user else None,
            "user_email": r.user.email if r.user else None, "status": r.status, "note": r.note,
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "decided_at": r.decided_at.isoformat() if r.decided_at else None, "decision_note": r.decision_note,
            "entries": entries}


def _payload(r: models.TimetableRequest) -> TimetableIn:
    return TimetableIn(entries=[TimetableEntry(**e) for e in json.loads(r.entries_json)])


# ------------------------------------------------------------------ staff side
@router.get("/api/timetable-requests/mine")
def my_requests(db: Session = Depends(get_db), user=Depends(require_staff)):
    rooms = (db.query(models.Door).filter(models.Door.category == "access_service").order_by(models.Door.code).all())
    courses = [a.course for a in db.query(models.CourseAssignment)
               .filter(models.CourseAssignment.user_id == user.user_id, models.CourseAssignment.status == "active").all() if a.course]
    recent = (db.query(models.TimetableRequest).filter(models.TimetableRequest.user_id == user.user_id)
              .order_by(models.TimetableRequest.request_id.desc()).limit(5).all())
    return {"approved": _out(_rows(db, user.user_id)),
            "requests": [_view(db, r) for r in recent],
            "rooms": [{"door_id": d.door_id, "code": d.code, "name": d.name, "building": d.building} for d in rooms],
            "courses": [{"course_id": c.course_id, "code": c.code, "name": c.name} for c in courses]}


@router.post("/api/timetable-requests", status_code=201)
def submit_request(payload: RequestIn, db: Session = Depends(get_db), user=Depends(require_staff)):
    if not payload.entries:
        raise HTTPException(status_code=400, detail="Add at least one slot")
    validate_timetable(db, TimetableIn(entries=payload.entries))
    # A new proposal replaces the one still waiting.
    for old in db.query(models.TimetableRequest).filter_by(user_id=user.user_id, status="pending").all():
        old.status = "cancelled"
        old.decided_at = datetime.datetime.utcnow()
    r = models.TimetableRequest(user_id=user.user_id, note=payload.note, entries_json=json.dumps(
        [json.loads(e.model_dump_json()) for e in payload.entries]))
    db.add(r)
    db.commit()
    db.refresh(r)
    audit_service.log(db, user, "timetable_request", "timetable_request", resource_id=r.request_id, resource_label=user.email,
                      description=f"{user.email} proposed a timetable with {len(payload.entries)} rows")
    return _view(db, r)


@router.delete("/api/timetable-requests/{request_id}", status_code=204)
def cancel_request(request_id: int, db: Session = Depends(get_db), user=Depends(require_staff)):
    r = db.get(models.TimetableRequest, request_id)
    if not r or r.user_id != user.user_id:
        raise HTTPException(status_code=404, detail="Request not found")
    if r.status != "pending":
        raise HTTPException(status_code=400, detail="Only a pending request can be cancelled")
    r.status, r.decided_at = "cancelled", datetime.datetime.utcnow()
    db.commit()


# ------------------------------------------------------------------ admin side
@router.get("/api/timetable-requests")
def list_requests(status: str = "pending", user_id: Optional[int] = None, db: Session = Depends(get_db),
                  admin=Depends(security.require_admin)):
    q = db.query(models.TimetableRequest).filter(models.TimetableRequest.status == status)
    if user_id:
        q = q.filter(models.TimetableRequest.user_id == user_id)
    out = []
    for r in q.order_by(models.TimetableRequest.request_id).all():
        try:
            security.require_staff_access(r.user, admin, db)
        except HTTPException:
            continue                       # outside this admin's college/department scope
        out.append(_view(db, r))
    return out


def _decide(request_id: int, db: Session, admin) -> models.TimetableRequest:
    r = db.get(models.TimetableRequest, request_id)
    if not r:
        raise HTTPException(status_code=404, detail="Request not found")
    security.require_staff_access(r.user, admin, db)
    if r.status != "pending":
        raise HTTPException(status_code=400, detail="This request was already resolved")
    return r


@router.post("/api/timetable-requests/{request_id}/approve")
def approve_request(request_id: int, payload: DecisionIn = DecisionIn(), db: Session = Depends(get_db),
                    admin=Depends(security.require_admin)):
    r = _decide(request_id, db, admin)
    body = _payload(r)
    validate_timetable(db, body)           # a room may have been deleted since the request was made
    apply_timetable(db, r.user, body, admin)
    r.status, r.decided_at, r.decided_by_id, r.decision_note = "approved", datetime.datetime.utcnow(), admin.user_id, payload.note
    db.commit()
    audit_service.log(db, admin, "timetable_approve", "timetable_request", resource_id=r.request_id, resource_label=r.user.email,
                      description=f"Timetable of {r.user.email} approved ({len(body.entries)} rows, {settings.CAMPUS_TIMEZONE})")
    return _view(db, r)


@router.post("/api/timetable-requests/{request_id}/reject")
def reject_request(request_id: int, payload: DecisionIn = DecisionIn(), db: Session = Depends(get_db),
                   admin=Depends(security.require_admin)):
    r = _decide(request_id, db, admin)
    r.status, r.decided_at, r.decided_by_id, r.decision_note = "rejected", datetime.datetime.utcnow(), admin.user_id, payload.note
    db.commit()
    audit_service.log(db, admin, "timetable_reject", "timetable_request", resource_id=r.request_id, resource_label=r.user.email,
                      description=f"Timetable request of {r.user.email} rejected")
    return _view(db, r)
