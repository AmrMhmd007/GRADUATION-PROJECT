"""Lecture sessions, student attendance and the end-of-lecture Excel report.

Flow
  1. The assigned Doctor/TA is verified at the door inside their timetable window for a course
     -> open_session(): the door is held open until the lecture ends (the node gets `hold_seconds`).
  2. A student who shows their face while the session is open and who is enrolled (approved) in the course
     -> record_student(): attendance present/late. The student NEVER opens the door.
  3. A student recognised while the lecturer has not opened the door -> an admin alert ("student_waiting"),
     nothing opens.
  4. When the lecture ends -> finalize_due(): absent rows are added, an .xlsx is written and handed to the
     responsible Doctor/TA (their dashboard), then the session is closed.
"""
import datetime
import logging
import threading
from pathlib import Path

from .. import models
from ..config import settings
from ..database import SessionLocal
from . import access_authorization_service as authz
from . import door_monitor_service as mon

log = logging.getLogger("app.attendance")

TIMETABLE_TAG = "Timetable"
WAITING_TYPE = "student_waiting"
LATE_AFTER = datetime.timedelta(minutes=settings.ATTENDANCE_LATE_MINUTES)
MAX_HOLD_SECONDS = 6 * 3600
REPORT_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "attendance"   # NOT under /media (not public)


def _tz():
    return authz._tz(settings.CAMPUS_TIMEZONE)


def _local_to_utc(local_naive: datetime.datetime) -> datetime.datetime:
    return local_naive.replace(tzinfo=_tz()).astimezone(datetime.timezone.utc).replace(tzinfo=None)


def window_span(window: models.AccessWindow, now: datetime.datetime):
    """(start_utc, end_utc) of today's occurrence of a recurring window."""
    day = authz.campus_local(now).date()
    return (_local_to_utc(datetime.datetime.combine(day, window.start_time)),
            _local_to_utc(datetime.datetime.combine(day, window.end_time)))


def active_lecture_window(db, user, door, now):
    """The staff member's active recurring Timetable window for this door that is tied to a course, or None."""
    for w in (db.query(models.AccessWindow)
              .filter(models.AccessWindow.door_id == door.door_id, models.AccessWindow.user_id == user.user_id,
                      models.AccessWindow.recurring.is_(True), models.AccessWindow.reason == TIMETABLE_TAG,
                      models.AccessWindow.course_id.isnot(None)).all()):
        if authz.is_window_active(w, now)[0]:
            return w
    return None


def open_session(db, door, staff, window, now):
    """Get-or-create today's session for this window and clear any 'student waiting' alerts. Returns (session, hold_seconds)."""
    start, end = window_span(window, now)
    s = (db.query(models.LectureSession)
         .filter(models.LectureSession.door_id == door.door_id, models.LectureSession.starts_at == start,
                 models.LectureSession.course_id == window.course_id).first())
    if s is None:
        s = models.LectureSession(door_id=door.door_id, course_id=window.course_id, opener_id=staff.user_id,
                                  starts_at=start, ends_at=end, opened_at=now, status="open")
        db.add(s)
    for a in db.query(models.Alert).filter(models.Alert.door_id == door.door_id, models.Alert.type == WAITING_TYPE,
                                            models.Alert.resolved.is_(False)).all():
        a.resolved = True
    db.commit()
    db.refresh(s)
    hold = max(0, min(int((s.ends_at - now).total_seconds()), MAX_HOLD_SECONDS))
    return s, hold


def _open_session_for(db, door, now):
    return (db.query(models.LectureSession)
            .filter(models.LectureSession.door_id == door.door_id, models.LectureSession.status == "open",
                    models.LectureSession.ends_at > now).order_by(models.LectureSession.starts_at).first())


def _approved(db, student_id, course_id) -> bool:
    return db.query(models.StudentEnrollment).filter_by(student_id=student_id, course_id=course_id,
                                                        status="approved").first() is not None


def waiting_course(db, student, door, now):
    """An enrolled course whose lecturer-timetable window at this door is active right now, or None."""
    ids = [e.course_id for e in db.query(models.StudentEnrollment).filter_by(student_id=student.user_id, status="approved")]
    if not ids:
        return None
    for w in (db.query(models.AccessWindow)
              .filter(models.AccessWindow.door_id == door.door_id, models.AccessWindow.recurring.is_(True),
                      models.AccessWindow.reason == TIMETABLE_TAG, models.AccessWindow.course_id.in_(ids)).all()):
        if authz.is_window_active(w, now)[0]:
            return w.course
    return None


def student_decision(db, door, student, now, evidence_base, record):
    """Decision for a verified student. `record(result, reason, evidence)` stores the AccessEvent."""
    session = _open_session_for(db, door, now)
    if session is not None and session.course_id and _approved(db, student.user_id, session.course_id):
        rec = db.query(models.AttendanceRecord).filter_by(session_id=session.session_id, student_id=student.user_id).first()
        first = rec is None or rec.status == "absent"
        if rec is None:
            rec = models.AttendanceRecord(session_id=session.session_id, student_id=student.user_id, status="present")
            db.add(rec)
        if first:
            rec.status = "late" if now > session.starts_at + LATE_AFTER else "present"
            rec.recorded_at = now
        reason = f"Attendance {rec.status} for {session.course.code if session.course else 'lecture'}"
        e = record("granted", reason, {**evidence_base, "authorization_source": "attendance", "authorized": True,
                                        "session_id": session.session_id, "attendance": rec.status})
        mon.add_event(door.code, "attendance", f"{student.name}: {rec.status}")
        db.commit()
        return {"decision": "ATTENDANCE", "reason": reason, "event_id": e.event_id, "user_id": student.user_id,
                "attendance": rec.status}
    course = waiting_course(db, student, door, now)
    if course is not None:
        reason = f"{course.code}: the lecturer has not opened the door yet"
        e = record("denied", reason, {**evidence_base, "authorization_source": "attendance", "authorized": False,
                                       "reason": reason})
        exists = db.query(models.Alert).filter_by(door_id=door.door_id, type=WAITING_TYPE, resolved=False).first()
        if exists is None:
            db.add(models.Alert(door_id=door.door_id, type=WAITING_TYPE, severity="WARNING", requested_by=student.user_id,
                                alert_time=now))
        mon.add_event(door.code, "student_waiting", f"{student.name} is waiting for {course.code} (lecturer not here)")
        db.commit()
        return {"decision": "DENY", "reason": reason, "event_id": e.event_id, "user_id": student.user_id}
    reason = "No lecture for this student at this door right now"
    e = record("denied", reason, {**evidence_base, "authorization_source": "attendance", "authorized": False, "reason": reason})
    db.commit()
    return {"decision": "DENY", "reason": reason, "event_id": e.event_id, "user_id": student.user_id}


# ------------------------------------------------------------------ end of lecture
def build_xlsx(db, s: models.LectureSession, path: Path) -> dict:
    from openpyxl import Workbook
    from openpyxl.styles import Font
    rows = (db.query(models.AttendanceRecord, models.User)
            .join(models.User, models.User.user_id == models.AttendanceRecord.student_id)
            .filter(models.AttendanceRecord.session_id == s.session_id).order_by(models.User.name).all())
    wb = Workbook()
    ws = wb.active
    ws.title = "Attendance"
    local = lambda d: authz.campus_local(d).strftime("%Y-%m-%d %H:%M") if d else ""
    ws.append(["Course", f"{s.course.code} - {s.course.name}" if s.course else ""])
    ws.append(["Room", s.door.name if s.door else ""])
    ws.append(["Lecture", f"{local(s.starts_at)} to {local(s.ends_at)} ({settings.CAMPUS_TIMEZONE})"])
    ws.append(["Opened by", s.opener.name if s.opener else ""])
    ws.append([])
    ws.append(["Student ID", "Name", "Year", "Status", "Time"])
    for c in ws[6]:
        c.font = Font(bold=True)
    counts = {"present": 0, "late": 0, "absent": 0}
    for r, u in rows:
        counts[r.status] += 1
        ws.append([u.student_number or "", u.name, u.study_year or "", r.status.capitalize(), local(r.recorded_at)])
    ws.append([])
    ws.append(["Present", counts["present"], "Late", counts["late"], "Absent", counts["absent"]])
    for col, w in zip("ABCDE", (16, 30, 8, 12, 18)):
        ws.column_dimensions[col].width = w
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return counts


def finalize_session(db, s: models.LectureSession) -> models.AttendanceReport | None:
    if s.status == "closed":
        return None
    if s.course_id:
        enrolled = [e.student_id for e in db.query(models.StudentEnrollment).filter_by(course_id=s.course_id, status="approved")]
        have = {r.student_id for r in db.query(models.AttendanceRecord).filter_by(session_id=s.session_id)}
        for sid in enrolled:
            if sid not in have:
                db.add(models.AttendanceRecord(session_id=s.session_id, student_id=sid, status="absent"))
        db.flush()
    s.status = "closed"
    report = None
    if s.course_id:
        rel = f"session-{s.session_id}.xlsx"
        counts = build_xlsx(db, s, REPORT_DIR / rel)
        report = models.AttendanceReport(session_id=s.session_id, course_id=s.course_id, opener_id=s.opener_id,
                                         file_path=rel, present_count=counts["present"], late_count=counts["late"],
                                         absent_count=counts["absent"])
        db.add(report)
    db.commit()
    return report


def finalize_due(db, now=None) -> int:
    now = now or datetime.datetime.utcnow()
    n = 0
    for s in db.query(models.LectureSession).filter(models.LectureSession.status == "open",
                                                    models.LectureSession.ends_at <= now).all():
        try:
            finalize_session(db, s)
            n += 1
        except Exception:
            db.rollback()
            log.exception("could not finalize lecture session %s", s.session_id)
    return n


_stop = threading.Event()
_thread: threading.Thread | None = None


def _loop():
    while not _stop.wait(30):
        db = SessionLocal()
        try:
            finalize_due(db)
        except Exception:
            log.exception("attendance finalizer failed")
        finally:
            db.close()


def start():
    global _thread
    _stop.clear()
    _thread = threading.Thread(target=_loop, daemon=True, name="attendance-finalizer")
    _thread.start()


def stop():
    _stop.set()
