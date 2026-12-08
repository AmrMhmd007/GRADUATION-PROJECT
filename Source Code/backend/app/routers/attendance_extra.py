"""Attendance for lecturers beyond the per-lecture sheet: who is in the room right now, manual corrections
(audited, with a reason), and one Excel file for a whole course. Visibility follows the same rule as the sheets:
the lecturer who opened it, anyone assigned to the course, or an admin whose scope covers the lecturer."""
import datetime
import io
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import models, security
from ..database import get_db
from ..services import audit_service
from ..services.access_authorization_service import campus_local
from . import student_portal as sp

router = APIRouter(tags=["attendance"])
ALERT_BELOW = 75  # % attended under which a student is warned


def _can_see(db, user, s: models.LectureSession) -> bool:
    if user.role == "admin":
        return security.is_staff_authorized(s.opener, user, db)
    if s.opener_id == user.user_id:
        return True
    return bool(s.course_id) and db.query(models.CourseAssignment).filter_by(course_id=s.course_id, user_id=user.user_id).first() is not None


def _session_view(db, s):
    recs = {r.student_id: r for r in db.query(models.AttendanceRecord).filter_by(session_id=s.session_id)}
    enrolled = []
    if s.course_id:
        enrolled = [e.student for e in db.query(models.StudentEnrollment).filter_by(course_id=s.course_id, status="approved")]
    people = {u.user_id: u for u in enrolled}
    for sid in recs:
        people.setdefault(sid, db.get(models.User, sid))
    rows = []
    for sid, u in sorted(people.items(), key=lambda kv: (kv[1].name if kv[1] else "")):
        r = recs.get(sid)
        rows.append({"student_id": sid, "name": u.name if u else "?", "student_number": u.student_number if u else None,
                     "status": r.status if r else ("pending" if s.status == "open" else "absent"),
                     "time": campus_local(r.recorded_at).strftime("%H:%M") if r and r.recorded_at else None})
    return {"session_id": s.session_id, "status": s.status, "course": s.course.code if s.course else None,
            "course_name": s.course.name if s.course else None, "room": s.door.name if s.door else None,
            "date": campus_local(s.starts_at).strftime("%Y-%m-%d"),
            "time": f"{campus_local(s.starts_at):%H:%M}-{campus_local(s.ends_at):%H:%M}",
            "present": sum(1 for x in rows if x["status"] == "present"), "late": sum(1 for x in rows if x["status"] == "late"),
            "total": len(rows), "students": rows}


@router.get("/api/attendance/live")
def live(db: Session = Depends(get_db), user=Depends(security.get_current_user)):
    out = []
    for s in db.query(models.LectureSession).filter_by(status="open").order_by(models.LectureSession.starts_at):
        if _can_see(db, user, s):
            out.append(_session_view(db, s))
    return out


@router.get("/api/attendance/sessions/{session_id}")
def session_detail(session_id: int, db: Session = Depends(get_db), user=Depends(security.get_current_user)):
    s = db.get(models.LectureSession, session_id)
    if not s or not _can_see(db, user, s):
        raise HTTPException(404, "Lecture not found")
    return _session_view(db, s)


class Correction(BaseModel):
    status: Literal["present", "late", "absent"]
    reason: str = Field(min_length=3, max_length=200)


@router.put("/api/attendance/sessions/{session_id}/students/{student_id}")
def correct(session_id: int, student_id: int, p: Correction, db: Session = Depends(get_db), user=Depends(security.get_current_user)):
    if user.role == "student":
        raise HTTPException(403, "Not allowed")
    s = db.get(models.LectureSession, session_id)
    if not s or not _can_see(db, user, s):
        raise HTTPException(404, "Lecture not found")
    st = db.get(models.User, student_id)
    if not st or st.role != "student":
        raise HTTPException(404, "Student not found")
    r = db.query(models.AttendanceRecord).filter_by(session_id=session_id, student_id=student_id).first()
    old = r.status if r else "none"
    if r is None:
        r = models.AttendanceRecord(session_id=session_id, student_id=student_id, status=p.status)
        db.add(r)
    r.status = p.status
    if p.status == "absent":
        r.recorded_at = None
    elif r.recorded_at is None:
        r.recorded_at = datetime.datetime.utcnow()
    db.flush()
    # keep the stored sheet + its counts in step with the correction
    rep = db.query(models.AttendanceReport).filter_by(session_id=session_id).first()
    if rep:
        from ..services import attendance_service as att
        counts = att.build_xlsx(db, s, att.REPORT_DIR / rep.file_path)
        rep.present_count, rep.late_count, rep.absent_count = counts["present"], counts["late"], counts["absent"]
    db.commit()
    audit_service.log(db, actor=user, action="update", resource_type="attendance", resource_id=session_id,
                      resource_label=f"{st.name} ({st.student_number or st.email})",
                      description=f"attendance changed {old} -> {p.status}: {p.reason}")
    return _session_view(db, s)


@router.get("/api/attendance/course/{course_id}/export")
def course_export(course_id: int, db: Session = Depends(get_db), user=Depends(security.get_current_user)):
    """One workbook: a row per student, a column per finished lecture, plus totals and attended %."""
    c = db.get(models.Course, course_id)
    if not c:
        raise HTTPException(404, "Course not found")
    sessions = [s for s in db.query(models.LectureSession).filter_by(course_id=course_id, status="closed")
                .order_by(models.LectureSession.starts_at).all() if _can_see(db, user, s)]
    if not sessions:
        raise HTTPException(404, "No finished lectures you can see for this course yet")
    from openpyxl import Workbook
    from openpyxl.styles import Font
    recs = {}
    for r in db.query(models.AttendanceRecord).filter(models.AttendanceRecord.session_id.in_([s.session_id for s in sessions])):
        recs[(r.student_id, r.session_id)] = r.status
    ids = sorted({sid for sid, _ in recs}, key=lambda i: (db.get(models.User, i).name or ""))
    wb = Workbook()
    ws = wb.active
    ws.title = "Course attendance"
    ws.append([f"{c.code} - {c.name}"])
    ws.append([])
    ws.append(["Student ID", "Name"] + [f"{campus_local(s.starts_at):%m-%d %H:%M}" for s in sessions] + ["Present", "Late", "Absent", "Attended %"])
    for cell in ws[3]:
        cell.font = Font(bold=True)
    for sid in ids:
        u = db.get(models.User, sid)
        marks = [recs.get((sid, s.session_id), "") for s in sessions]
        pr, la, ab = marks.count("present"), marks.count("late"), marks.count("absent")
        tot = pr + la + ab
        ws.append([u.student_number or "", u.name] + [m[:1].upper() if m else "" for m in marks] + [pr, la, ab, round(100 * (pr + la) / tot) if tot else ""])
    ws.append([])
    ws.append(["P = present, L = late, A = absent"])
    ws.column_dimensions["B"].width = 30
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f'attachment; filename="attendance-{c.code}-all.xlsx"'})


@router.get("/api/attendance/my-courses")
def my_courses(db: Session = Depends(get_db), user=Depends(security.get_current_user)):
    """Courses a lecturer can export a whole-course sheet for (the ones they opened or are assigned to)."""
    ids = {r[0] for r in db.query(models.LectureSession.course_id).filter(models.LectureSession.status == "closed",
           models.LectureSession.course_id.isnot(None), models.LectureSession.opener_id == user.user_id)}
    ids |= {a.course_id for a in db.query(models.CourseAssignment).filter_by(user_id=user.user_id)}
    return [{"course_id": c.course_id, "code": c.code, "name": c.name} for c in db.query(models.Course).filter(models.Course.course_id.in_(ids)).order_by(models.Course.code)] if ids else []
