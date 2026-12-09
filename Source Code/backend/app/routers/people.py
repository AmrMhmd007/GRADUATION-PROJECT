"""One place to find any doctor, TA or student: search by name, e-mail, ID or department, filter by role and
activation, and open a profile. Admin scope is respected (a college admin only sees their college)."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session

from .. import models, security
from ..database import get_db

router = APIRouter(prefix="/api/admin/people", tags=["people"])
ROLES = ("doctor", "instructor", "student")


def _row(u):
    return {"user_id": u.user_id, "name": u.name, "email": u.email, "role": u.role,
            "title": u.academic_title, "staff_id": u.staff_id, "student_number": u.student_number,
            "department": u.department.name if u.department else None, "study_year": u.study_year,
            "status": u.status, "activated": not u.must_change_password}


@router.get("")
def search(q: Optional[str] = None, role: Optional[str] = None, activated: Optional[bool] = None,
           limit: int = 300, db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    qq = db.query(models.User).filter(models.User.role.in_(ROLES))
    if role in ROLES:
        qq = qq.filter(models.User.role == role)
    if activated is not None:
        qq = qq.filter(models.User.must_change_password.is_(not activated))
    allowed = security.authorized_faculty_ids(admin, db)
    if allowed is not None:
        qq = qq.filter(models.User.faculty_id.in_(allowed))
    if q and q.strip():
        like = f"%{q.strip().lower()}%"
        from sqlalchemy import func
        qq = qq.filter(or_(func.lower(models.User.name).like(like), func.lower(models.User.email).like(like),
                           func.lower(func.coalesce(models.User.student_number, "")).like(like),
                           func.lower(func.coalesce(models.User.staff_id, "")).like(like)))
    total = qq.count()
    rows = qq.order_by(models.User.name).limit(min(max(limit, 1), 1000)).all()
    return {"total": total, "people": [_row(u) for u in rows]}


@router.get("/{user_id}")
def staff_profile(user_id: int, db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    """Doctor/TA profile. (Students have their own, richer profile at /api/students/{id}/profile.)"""
    u = db.get(models.User, user_id)
    if not u or u.role not in ("doctor", "instructor"):
        raise HTTPException(404, "Doctor / TA not found")
    security.require_staff_access(u, admin, db)
    courses = [{"code": a.course.code, "name": a.course.name} for a in db.query(models.CourseAssignment).filter_by(user_id=user_id) if a.course]
    windows = db.query(models.AccessWindow).filter_by(user_id=user_id).count()
    doors = db.query(models.DoorAssignment).filter_by(instructor_id=user_id).count()
    face = None
    try:
        from ..services import face_service
        face = face_service.face_status(db, user_id)
    except Exception:  # noqa: BLE001
        face = None
    logs = (db.query(models.AuditLog)
            .filter(((models.AuditLog.resource_id == user_id) & models.AuditLog.resource_type.in_(["user", "face"]))
                    | (models.AuditLog.actor_user_id == user_id))
            .order_by(models.AuditLog.timestamp.desc()).limit(25).all())
    return {**_row(u), "phone": u.phone, "specialization": u.specialization, "created_at": u.created_at,
            "courses": courses, "door_windows": windows, "doors_allowed": doors, "face": face,
            "history": [{"when": l.timestamp, "who": l.actor_email, "action": l.action, "what": l.resource_label, "note": l.description} for l in logs]}
