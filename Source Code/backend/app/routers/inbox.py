"""Admin inbox: everything that is waiting for an administrator, in one place (read-only summary; the actions use
the existing endpoints: bulk enrollment decision, alert resolve, password-reset review)."""
import datetime
import secrets
import string
from typing import List, Optional

from fastapi import HTTPException, APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import models, security
from ..database import get_db
from ..services import audit_service

router = APIRouter(tags=["inbox"])
LIMIT = 30


@router.get("/api/admin/inbox")
def inbox(db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    allowed = security.authorized_faculty_ids(admin, db)

    def in_scope(user):
        return allowed is None or (user is not None and user.faculty_id in allowed)

    # students waiting for course-registration approval, one entry per student
    by_student = {}
    for e in (db.query(models.StudentEnrollment).filter_by(status="pending").order_by(models.StudentEnrollment.requested_at).all()):
        st = db.get(models.User, e.student_id)
        if not in_scope(st):
            continue
        g = by_student.setdefault(e.student_id, {"student_id": e.student_id, "name": st.name, "student_number": st.student_number,
                                                 "study_year": st.study_year, "courses": [], "enrollment_ids": [],
                                                 "requested_at": e.requested_at})
        c = db.get(models.Course, e.course_id)
        g["courses"].append(c.code if c else "?")
        g["enrollment_ids"].append(e.enrollment_id)
    enrollments = list(by_student.values())

    waiting = []
    for a in (db.query(models.Alert).filter_by(type="student_waiting", resolved=False).order_by(models.Alert.alert_time.desc()).limit(LIMIT)):
        st = db.get(models.User, a.requested_by) if a.requested_by else None
        if allowed is not None and not in_scope(st):
            continue
        waiting.append({"alert_id": a.alert_id, "student": st.name if st else "A student", "door": a.door.name if a.door else "a room",
                        "alert_time": a.alert_time})

    resets = []
    for r in db.query(models.PasswordResetRequest).filter_by(status="pending").order_by(models.PasswordResetRequest.requested_at):
        if in_scope(r.user):
            resets.append({"request_id": r.request_id, "name": r.user_name, "email": r.user_email, "requested_at": r.requested_at})

    inactive = []
    q = db.query(models.User).filter(models.User.must_change_password.is_(True),
                                     models.User.role.in_(["doctor", "instructor", "student"])).order_by(models.User.created_at.desc())
    for u in q.all():
        if in_scope(u):
            inactive.append({"user_id": u.user_id, "name": u.name, "email": u.email, "role": u.role, "created_at": u.created_at,
                             "department": u.department.name if getattr(u, "department", None) else None,
                             "study_year": getattr(u, "study_year", None),
                             "expires_at": u.activation_expires_at, "sent_at": u.activation_sent_at,
                             "expired": bool(u.activation_expires_at and u.activation_expires_at < datetime.datetime.utcnow())})

    return {
        "counts": {"enrollments": len(enrollments), "waiting": len(waiting), "password_resets": len(resets),
                   "not_activated": len(inactive)},
        "total": len(enrollments) + len(waiting) + len(resets),
        "enrollments": enrollments[:LIMIT], "waiting_students": waiting, "password_resets": resets[:LIMIT],
        "not_activated": inactive[:500],
    }


@router.get("/api/admin/overview")
def overview(db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    """Live counts for the admin's home screen and the 5-step setup checklist (scoped to the admin's colleges)."""
    allowed = security.authorized_faculty_ids(admin, db)

    def users(role):
        q = db.query(func.count(models.User.user_id)).filter(models.User.role == role)
        if allowed is not None:
            q = q.filter(models.User.faculty_id.in_(allowed))
        return q.scalar() or 0

    dq = db.query(func.count(models.Department.department_id))
    if allowed is not None:
        dq = dq.filter(models.Department.faculty_id.in_(allowed))
    cq = db.query(func.count(models.Course.course_id)).join(models.Department, models.Course.department_id == models.Department.department_id)
    sq = (db.query(func.count(models.CourseSlot.slot_id)).join(models.Course, models.CourseSlot.course_id == models.Course.course_id)
          .join(models.Department, models.Course.department_id == models.Department.department_id))
    if allowed is not None:
        cq, sq = cq.filter(models.Department.faculty_id.in_(allowed)), sq.filter(models.Department.faculty_id.in_(allowed))
    colleges = db.query(func.count(models.Faculty.faculty_id))
    if allowed is not None:
        colleges = colleges.filter(models.Faculty.faculty_id.in_(allowed))
    colleges, departments, courses, slots = colleges.scalar() or 0, dq.scalar() or 0, cq.scalar() or 0, sq.scalar() or 0
    doctors, tas, students = users("doctor"), users("instructor"), users("student")
    not_active = (db.query(func.count(models.User.user_id)).filter(models.User.must_change_password.is_(True),
                  models.User.role.in_(["doctor", "instructor", "student"])).scalar() or 0)
    doors = db.query(func.count(models.Door.door_id)).scalar() or 0
    buildings = db.query(func.count(models.Building.building_id)).scalar() or 0

    now = datetime.datetime.utcnow()
    week = now - datetime.timedelta(days=7)
    recs = dict(db.query(models.AttendanceRecord.status, func.count()).join(
        models.LectureSession, models.AttendanceRecord.session_id == models.LectureSession.session_id)
        .filter(models.LectureSession.starts_at >= week).group_by(models.AttendanceRecord.status).all())
    total_rec = sum(recs.values())
    rate = round(100 * (recs.get("present", 0) + recs.get("late", 0)) / total_rec) if total_rec else None
    sessions_week = db.query(func.count(models.LectureSession.session_id)).filter(models.LectureSession.starts_at >= week).scalar() or 0
    door_events = db.query(func.count(models.AccessEvent.event_id)).scalar() or 0

    steps = [
        {"key": "org", "title": "Add your college and departments", "done": colleges > 0 and departments > 0,
         "detail": f"{colleges} college(s), {departments} department(s)", "go": "academic:colleges"},
        {"key": "timetable", "title": "Upload the timetable (PDF or Excel)", "done": courses > 0 and slots > 0,
         "detail": f"{courses} courses, {slots} weekly classes", "go": "academic:courses"},
        {"key": "staff", "title": "Review the doctors and teaching assistants", "done": (doctors + tas) > 0,
         "detail": f"{doctors} doctors, {tas} TAs", "go": "academic:doctors"},
        {"key": "invite", "title": "Send everyone their activation details", "done": (doctors + tas + students) > 0 and not_active == 0,
         "detail": f"{not_active} account(s) not activated yet" if not_active else "Everyone has activated", "go": "inbox"},
        {"key": "door", "title": "Test a door with a real face", "done": door_events > 0,
         "detail": f"{doors} door(s) registered, {door_events} access event(s)", "go": "security"},
    ]
    return {"colleges": colleges, "departments": departments, "courses": courses, "classes": slots, "doctors": doctors,
            "tas": tas, "students": students, "not_activated": not_active, "doors": doors, "buildings": buildings,
            "sessions_week": sessions_week, "attendance_rate_week": rate, "steps": steps,
            "setup_done": all(x["done"] for x in steps)}


class CodesIn(BaseModel):
    user_ids: Optional[List[int]] = None  # None / empty = every not-yet-activated account in the admin's scope
    expires_days: Optional[int] = 7       # code stops working after this many days (None = never)
    reset: bool = False                   # also re-issue for ALREADY-activated accounts (forgotten password): needs reauth
    reauth_email: Optional[str] = None
    reauth_password: Optional[str] = None


@router.post("/api/admin/activation-codes")
def issue_activation_codes(p: CodesIn, db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    """(Re)issue activation codes for accounts that have not been activated yet. The code is the account's temporary
    password; the person enters it once under "Activate your account" and chooses their own. Old codes stop working.
    Activated accounts are never touched."""
    allowed = security.authorized_faculty_ids(admin, db)
    q = db.query(models.User).filter(models.User.role.in_(["doctor", "instructor", "student"]))
    if p.reset:
        if not p.user_ids:
            raise HTTPException(400, "Choose the accounts to reset")
        security.require_reauth(db, admin, p.reauth_email or "", p.reauth_password or "")
    else:
        q = q.filter(models.User.must_change_password.is_(True))
    if p.user_ids:
        q = q.filter(models.User.user_id.in_(p.user_ids))
    out = []
    alphabet = string.ascii_uppercase.replace("O", "").replace("I", "") + string.digits.replace("0", "").replace("1", "")
    for u in q.all():
        if allowed is not None and u.faculty_id not in allowed:
            continue
        code = "".join(secrets.choice(alphabet) for _ in range(8))
        u.password_hash = security.hash_password(code)
        u.activation_expires_at = (datetime.datetime.utcnow() + datetime.timedelta(days=p.expires_days)) if p.expires_days else None
        u.activation_sent_at = None
        u.must_change_password = True
        out.append({"user_id": u.user_id, "name": u.name, "email": u.email, "role": u.role, "code": code})
    db.commit()
    if out:
        audit_service.log(db, actor=admin, action="update", resource_type="user", resource_label=f"{len(out)} account(s)",
                          description="issued new activation codes")
    return {"issued": out}


class SentIn(BaseModel):
    user_ids: List[int]
    sent: bool = True


@router.post("/api/admin/activation-codes/mark-sent")
def mark_codes_sent(p: SentIn, db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    """Record that the invitation was handed to these people (so the list can show who still has to be told)."""
    allowed = security.authorized_faculty_ids(admin, db)
    n = 0
    for u in db.query(models.User).filter(models.User.user_id.in_(p.user_ids), models.User.must_change_password.is_(True)).all():
        if allowed is not None and u.faculty_id not in allowed:
            continue
        u.activation_sent_at = datetime.datetime.utcnow() if p.sent else None
        n += 1
    db.commit()
    return {"updated": n}
