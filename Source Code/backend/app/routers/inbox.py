"""Admin inbox: everything that is waiting for an administrator, in one place (read-only summary; the actions use
the existing endpoints: bulk enrollment decision, alert resolve, password-reset review)."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import models, security
from ..database import get_db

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
            inactive.append({"user_id": u.user_id, "name": u.name, "email": u.email, "role": u.role, "created_at": u.created_at})

    return {
        "counts": {"enrollments": len(enrollments), "waiting": len(waiting), "password_resets": len(resets),
                   "not_activated": len(inactive)},
        "total": len(enrollments) + len(waiting) + len(resets),
        "enrollments": enrollments[:LIMIT], "waiting_students": waiting, "password_resets": resets[:LIMIT],
        "not_activated": inactive[:LIMIT],
    }
