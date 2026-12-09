"""Student portal (the student's own view), course-enrollment approval (admin) and attendance reports (staff).

Students can only reach /api/student/* plus their own Face ID setup (/api/face/me/*): every other route
refuses a student session (security.get_current_user). A student never opens a door; they are recorded as
attending lectures that the assigned Doctor/TA opened (see services/attendance_service.py)."""
import datetime
import os
import re
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import models, security
from ..database import get_db
from ..services import attendance_service as att
from ..services import audit_service

router = APIRouter(tags=["students"])
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


class EnrollRequest(BaseModel):
    course_id: int


class Decision(BaseModel):
    decision: Literal["approve", "reject"]
    note: Optional[str] = None   # reason shown to the student when rejecting


def _course_row(c):
    return {"course_id": c.course_id, "code": c.code, "name": c.name, "department_name": c.department_name}


# ------------------------------------------------------------------ student side
DAY_NAMES = DAYS


def semester_number(course):
    m = re.search(r"\d+", course.semester or "")
    return int(m.group()) if m else None


def _classes(db, course_id, group):
    out = []
    for sl in (db.query(models.CourseSlot).filter(models.CourseSlot.course_id == course_id)
               .order_by(models.CourseSlot.day_of_week, models.CourseSlot.start_time).all()):
        if group and sl.group_label and sl.group_label != group:
            continue
        out.append({"day": DAYS[sl.day_of_week], "start_time": sl.start_time.strftime("%H:%M"),
                    "end_time": sl.end_time.strftime("%H:%M"), "kind": sl.kind,
                    "room": sl.door.name if sl.door else sl.room_label, "group": sl.group_label})
    return out


def course_year(course):
    """The study year a course belongs to, from its free-text level ("5", "Year 5", "5th"); None if unset."""
    m = re.search(r"\d+", course.level or "")
    return int(m.group()) if m else None


@router.get("/api/student/courses")
def available_courses(year: Optional[str] = None, student=Depends(security.require_student), db: Session = Depends(get_db)):
    """Courses of the student's college with their current request status. Default: the student's own study year;
    ?year=N another year, ?year=all every year (e.g. a course failed earlier). The student registers manually."""
    q = db.query(models.Course).join(models.Department, models.Course.department_id == models.Department.department_id)
    if student.faculty_id:
        q = q.filter(models.Department.faculty_id == student.faculty_id)
    mine = {e.course_id: e for e in db.query(models.StudentEnrollment).filter_by(student_id=student.user_id)}
    out = []
    rows = [c for c in q.filter(models.Course.status == "active").order_by(models.Course.semester, models.Course.code).all()
            if year == "all" or course_year(c) == (int(year) if year and year.isdigit() else student.study_year)]
    # each department has its own study plan: show the student's own department's courses of their year
    # (a department with no plan for that year -> the whole college's courses of that year, as before)
    own = [c for c in rows if c.department_id == student.department_id]
    if own:
        rows = own
    for c in rows:
        e = mine.get(c.course_id)
        out.append({**_course_row(c), "year": course_year(c) or student.study_year, "semester": semester_number(c) or c.semester,
                    "same_department": c.department_id == student.department_id,
                    "classes": _classes(db, c.course_id, student.student_group),
                    "status": e.status if e else None, "enrollment_id": e.enrollment_id if e else None,
                    "note": e.decision_note if e and e.status == "rejected" else None})
    out.sort(key=lambda r: (r["year"] or 0, r["semester"] if isinstance(r["semester"], int) else 99, not r["same_department"], r["code"]))
    return out


@router.post("/api/student/enrollments", status_code=201)
def request_enrollment(payload: EnrollRequest, student=Depends(security.require_student), db: Session = Depends(get_db)):
    course = db.get(models.Course, payload.course_id)
    if not course:
        raise HTTPException(status_code=404, detail="Course not found")
    if student.faculty_id and course.faculty_id != student.faculty_id:
        raise HTTPException(status_code=403, detail="That course belongs to another college")
    e = db.query(models.StudentEnrollment).filter_by(student_id=student.user_id, course_id=course.course_id).first()
    if e and e.status in ("pending", "approved"):
        raise HTTPException(status_code=409, detail=f"Already {e.status}")
    # The student registers themself: approved at once. Set STUDENT_ENROLLMENT_APPROVAL=1 to require admin approval.
    needs_approval = os.getenv("STUDENT_ENROLLMENT_APPROVAL", "").lower() in ("1", "true", "yes")
    now = datetime.datetime.utcnow()
    status = "pending" if needs_approval else "approved"
    if e:                      # a rejected / removed registration can be made again
        e.status, e.requested_at, e.decided_at, e.decided_by_id = status, now, (None if needs_approval else now), None
        e.decision_note = None
    else:
        e = models.StudentEnrollment(student_id=student.user_id, course_id=course.course_id, status=status,
                                     decided_at=None if needs_approval else now)
        db.add(e)
    db.commit()
    audit_service.log(db, student, "enrollment_request", "student_enrollment", resource_id=e.enrollment_id,
                      resource_label=f"{student.name} -> {course.code}")
    return {"enrollment_id": e.enrollment_id, "status": e.status}


@router.delete("/api/student/enrollments/{enrollment_id}", status_code=204)
def cancel_enrollment(enrollment_id: int, student=Depends(security.require_student), db: Session = Depends(get_db)):
    e = db.get(models.StudentEnrollment, enrollment_id)
    if not e or e.student_id != student.user_id:
        raise HTTPException(status_code=404, detail="Not found")
    db.delete(e)
    db.commit()


@router.get("/api/student/timetable")
def my_timetable(student=Depends(security.require_student), db: Session = Depends(get_db)):
    """Weekly classes of the approved courses; if the student has a group (e.g. G3) only that group's sections."""
    enr = db.query(models.StudentEnrollment).filter_by(student_id=student.user_id).all()
    approved = [e.course_id for e in enr if e.status == "approved"]
    lectures = []
    if approved:
        q = db.query(models.CourseSlot).filter(models.CourseSlot.course_id.in_(approved))
        for sl in q.order_by(models.CourseSlot.day_of_week, models.CourseSlot.start_time).all():
            if student.student_group and sl.group_label and sl.group_label != student.student_group:
                continue
            lectures.append({"course_id": sl.course_id, "course_code": sl.course.code, "course_name": sl.course.name,
                             "kind": sl.kind, "room": sl.door.name if sl.door else sl.room_label,
                             "day_of_week": sl.day_of_week, "day": DAYS[sl.day_of_week],
                             "start_time": sl.start_time.strftime("%H:%M"), "end_time": sl.end_time.strftime("%H:%M"),
                             "instructor": sl.instructor_label, "group": sl.group_label})
    return {"lectures": lectures, "group": student.student_group,
            "enrollments": [{"enrollment_id": e.enrollment_id, "status": e.status, **_course_row(e.course)} for e in enr]}


@router.get("/api/student/attendance")
def my_attendance(student=Depends(security.require_student), db: Session = Depends(get_db)):
    rows = (db.query(models.AttendanceRecord, models.LectureSession)
            .join(models.LectureSession, models.LectureSession.session_id == models.AttendanceRecord.session_id)
            .filter(models.AttendanceRecord.student_id == student.user_id, models.LectureSession.status == "closed")
            .order_by(models.LectureSession.starts_at.desc()).all())
    from ..services.access_authorization_service import campus_local
    per = {}
    out = []
    for r, s in rows:
        code = s.course.code if s.course else "-"
        c = per.setdefault(code, {"course": code, "present": 0, "late": 0, "absent": 0})
        c[r.status] += 1
        out.append({"course": code, "date": campus_local(s.starts_at).strftime("%Y-%m-%d"),
                    "status": r.status, "time": campus_local(r.recorded_at).strftime("%H:%M") if r.recorded_at else None})
    for c in per.values():
        total = c["present"] + c["late"] + c["absent"]
        c["attended_percent"] = round(100 * (c["present"] + c["late"]) / total) if total else None
        c["at_risk"] = bool(total >= 3 and c["attended_percent"] is not None and c["attended_percent"] < 75)
    return {"summary": list(per.values()), "records": out[:200]}


# ------------------------------------------------------------------ admin: approve registrations
def _enr_out(e):
    s = e.student
    return {"enrollment_id": e.enrollment_id, "status": e.status, "requested_at": e.requested_at,
            "student_id": s.user_id, "student_name": s.name, "student_number": s.student_number,
            "study_year": s.study_year, "department_name": s.department_name, **_course_row(e.course)}


@router.get("/api/student-enrollments")
def list_enrollments(status: Optional[str] = "pending", db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    q = db.query(models.StudentEnrollment)
    if status:
        q = q.filter(models.StudentEnrollment.status == status)
    out = []
    for e in q.order_by(models.StudentEnrollment.requested_at).limit(500).all():
        if security.is_staff_authorized(e.student, admin, db):
            out.append(_enr_out(e))
    return out


@router.post("/api/student-enrollments/{enrollment_id}/decision")
def decide_enrollment(enrollment_id: int, payload: Decision, db: Session = Depends(get_db),
                      admin=Depends(security.require_admin)):
    e = db.get(models.StudentEnrollment, enrollment_id)
    if not e:
        raise HTTPException(status_code=404, detail="Not found")
    security.require_staff_access(e.student, admin, db)
    e.status = "approved" if payload.decision == "approve" else "rejected"
    e.decided_at, e.decided_by_id = datetime.datetime.utcnow(), admin.user_id
    e.decision_note = ((payload.note or "").strip()[:200] or None) if payload.decision == "reject" else None
    db.commit()
    audit_service.log(db, admin, "enrollment_" + e.status, "student_enrollment", resource_id=e.enrollment_id,
                      resource_label=f"{e.student.name} -> {e.course.code}")
    return _enr_out(e)


class BulkDecision(BaseModel):
    enrollment_ids: List[int]
    decision: Literal["approve", "reject"]
    note: Optional[str] = None


@router.post("/api/student-enrollments/bulk-decision")
def bulk_decision(payload: BulkDecision, db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    """Approve or reject several pending registrations at once (the notification's one-click action)."""
    done = 0
    for eid in payload.enrollment_ids[:200]:
        e = db.get(models.StudentEnrollment, eid)
        if not e or e.status != "pending" or not security.is_staff_authorized(e.student, admin, db):
            continue
        e.status = "approved" if payload.decision == "approve" else "rejected"
        e.decided_at, e.decided_by_id = datetime.datetime.utcnow(), admin.user_id
        e.decision_note = ((payload.note or "").strip()[:200] or None) if payload.decision == "reject" else None
        done += 1
    db.commit()
    audit_service.log(db, admin, "enrollment_bulk_" + payload.decision, "student_enrollment",
                      description=f"{done} registrations")
    return {"decided": done}


@router.post("/api/students/{user_id}/enrollments", status_code=201)
def admin_enroll(user_id: int, payload: EnrollRequest, db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    s = db.get(models.User, user_id)
    if not s or s.role != "student":
        raise HTTPException(status_code=404, detail="Student not found")
    security.require_staff_access(s, admin, db)
    if not db.get(models.Course, payload.course_id):
        raise HTTPException(status_code=404, detail="Course not found")
    e = db.query(models.StudentEnrollment).filter_by(student_id=user_id, course_id=payload.course_id).first()
    if e is None:
        e = models.StudentEnrollment(student_id=user_id, course_id=payload.course_id)
        db.add(e)
    e.status, e.decided_at, e.decided_by_id = "approved", datetime.datetime.utcnow(), admin.user_id
    db.commit()
    return _enr_out(e)


# ------------------------------------------------------------------ staff: attendance reports (Excel)
def _report_visible(db, user, r) -> bool:
    if user.role == "admin":
        return security.is_staff_authorized(r.session.opener, user, db)
    if r.opener_id == user.user_id:
        return True
    return db.query(models.CourseAssignment).filter_by(course_id=r.course_id, user_id=user.user_id).first() is not None


@router.get("/api/attendance/reports")
def list_reports(db: Session = Depends(get_db), user=Depends(security.get_current_user)):
    from ..services.access_authorization_service import campus_local
    out = []
    for r in db.query(models.AttendanceReport).order_by(models.AttendanceReport.created_at.desc()).limit(300).all():
        if _report_visible(db, user, r):
            s = r.session
            out.append({"report_id": r.report_id, "course": r.course.code if r.course else None,
                        "course_name": r.course.name if r.course else None,
                        "room": s.door.name if s.door else None,
                        "date": campus_local(s.starts_at).strftime("%Y-%m-%d"),
                        "time": f"{campus_local(s.starts_at).strftime('%H:%M')}-{campus_local(s.ends_at).strftime('%H:%M')}",
                        "present": r.present_count, "late": r.late_count, "absent": r.absent_count,
                        "created_at": r.created_at})
    return out


@router.get("/api/attendance/reports/{report_id}/download")
def download_report(report_id: int, db: Session = Depends(get_db), user=Depends(security.get_current_user)):
    r = db.get(models.AttendanceReport, report_id)
    if not r or not _report_visible(db, user, r):
        raise HTTPException(status_code=404, detail="Report not found")
    path = att.REPORT_DIR / r.file_path
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Report file is missing")
    name = f"attendance-{r.course.code if r.course else r.session_id}-{r.session.starts_at:%Y%m%d}.xlsx"
    return FileResponse(path, filename=name,
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
