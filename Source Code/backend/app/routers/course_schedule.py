"""Course schedules: when/where each course meets and who teaches it.

A slot is a recurring Timetable AccessWindow for the lecturer (same table the staff timetable editor and the
door/attendance logic already use), tagged with the course. Admins add slots one by one or import an Excel
sheet with every schedule at once. Students' timetables and attendance are derived from these slots."""
import datetime
import io
import json
from typing import Dict, List, Optional, Union

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from .. import models, security
from ..database import get_db
from ..services import audit_service
from ..services import schedule_import_service as imp
from ..services import schedule_parser as parser

router = APIRouter(tags=["course-schedule"])
TAG = "Timetable"
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MAX_UPLOAD_BYTES = 25 * 1024 * 1024


class SlotIn(BaseModel):
    user_id: int
    door_id: int
    day_of_week: int = Field(ge=0, le=6)
    start_time: datetime.time
    end_time: datetime.time
    kind: str = Field(default="lecture", pattern="^(lecture|tutorial|lab|online)$")
    group: Optional[str] = None


def _course(db, admin, course_id):
    c = db.get(models.Course, course_id)
    if not c:
        raise HTTPException(status_code=404, detail="Course not found")
    security.require_department_access(c.department, admin, db)
    return c


def _slot_out(sl):
    lecturers = []
    if sl.lecturer_ids:
        from sqlalchemy.orm import object_session
        db = object_session(sl)
        lecturers = [u.name for u in db.query(models.User).filter(models.User.user_id.in_(
            [int(x) for x in sl.lecturer_ids.split(",") if x])).all()]
    return {"slot_id": sl.slot_id, "kind": sl.kind, "day_of_week": sl.day_of_week, "day": DAYS[sl.day_of_week],
            "start_time": sl.start_time.strftime("%H:%M"), "end_time": sl.end_time.strftime("%H:%M"),
            "room": sl.door.name if sl.door else sl.room_label, "room_label": sl.room_label, "group": sl.group_label,
            "section_id": sl.section_id, "lecturer": ", ".join(lecturers) or sl.instructor_label,
            "matched": bool(lecturers)}


def _slots(db, course_id):
    return (db.query(models.CourseSlot).filter(models.CourseSlot.course_id == course_id)
            .order_by(models.CourseSlot.day_of_week, models.CourseSlot.start_time).all())


@router.get("/api/course-schedule/summary")
def schedule_summary(db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    """{course_id: {lecture: n, tutorial: n, lab: n, online: n}} so the Courses page can show what each course has."""
    out = {}
    for course_id, kind, n in (db.query(models.CourseSlot.course_id, models.CourseSlot.kind, func.count())
                               .group_by(models.CourseSlot.course_id, models.CourseSlot.kind).all()):
        out.setdefault(course_id, {})[kind] = n
    return out


@router.get("/api/course-schedule/mine")
def my_weekly_classes(db: Session = Depends(get_db), user=Depends(security.get_current_user)):
    """A Doctor's / TA's own weekly classes (every slot they are attached to), for the weekly grid."""
    if user.role not in ("doctor", "instructor"):
        raise HTTPException(status_code=403, detail="Only Doctors and TAs have a teaching timetable")
    out = []
    for sl in db.query(models.CourseSlot).filter(models.CourseSlot.lecturer_ids.isnot(None)).all():
        if str(user.user_id) not in (sl.lecturer_ids or "").split(","):
            continue
        c = sl.course
        out.append({"day": DAYS[sl.day_of_week], "day_of_week": sl.day_of_week, "start_time": sl.start_time.strftime("%H:%M"),
                    "end_time": sl.end_time.strftime("%H:%M"), "course_code": c.code if c else "", "course_name": c.name if c else "",
                    "kind": sl.kind, "room": sl.door.name if sl.door else sl.room_label, "group": sl.group_label,
                    "year": c.level if c else None})
    out.sort(key=lambda x: (x["day_of_week"], x["start_time"]))
    return out


@router.get("/api/courses/{course_id}/schedule")
def get_schedule(course_id: int, db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    _course(db, admin, course_id)
    return [_slot_out(sl) for sl in _slots(db, course_id)]


@router.post("/api/courses/{course_id}/schedule", status_code=201)
def add_slot(course_id: int, p: SlotIn, db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    c = _course(db, admin, course_id)
    if p.end_time <= p.start_time:
        raise HTTPException(status_code=400, detail="end time must be after start time")
    staff = db.get(models.User, p.user_id)
    if not staff or staff.role not in ("doctor", "instructor"):
        raise HTTPException(status_code=400, detail="lecturer must be a Doctor or Teaching Assistant")
    security.require_staff_access(staff, admin, db)
    door = db.get(models.Door, p.door_id)
    if not door:
        raise HTTPException(status_code=400, detail="room not found")
    if (db.query(models.CourseSlot).filter_by(course_id=course_id, day_of_week=p.day_of_week, start_time=p.start_time,
                                              end_time=p.end_time, door_id=p.door_id, kind=p.kind).first()):
        raise HTTPException(status_code=400, detail="this slot already exists")
    db.add(models.CourseSlot(course_id=course_id, kind=p.kind, day_of_week=p.day_of_week, start_time=p.start_time,
                             end_time=p.end_time, door_id=door.door_id, room_label=door.code, group_label=p.group or None,
                             instructor_label=staff.name, lecturer_ids=str(staff.user_id), source="manual"))
    db.add(models.AccessWindow(door_id=door.door_id, user_id=staff.user_id, course_id=course_id, recurring=True,
                               day_of_week=p.day_of_week, start_time=p.start_time, end_time=p.end_time, reason=TAG,
                               created_by_id=admin.user_id))
    db.commit()
    audit_service.log(db, admin, "course_schedule_add", "course", resource_id=course_id, resource_label=c.code,
                      description=f"{DAYS[p.day_of_week]} {p.start_time:%H:%M}-{p.end_time:%H:%M} {staff.email}")
    return [_slot_out(sl) for sl in _slots(db, course_id)]


class QuickClassIn(SlotIn):
    """One step from a lecturer's page: room + day + time + course (existing, or created here)."""
    course_id: Optional[int] = None
    course_code: Optional[str] = Field(default=None, max_length=40)
    course_name: Optional[str] = Field(default=None, max_length=160)
    year: Optional[str] = Field(default=None, max_length=20)


@router.post("/api/staff/{user_id}/classes", status_code=201)
def quick_add_class(user_id: int, p: QuickClassIn, db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    """Adds a class to a lecturer in one go: creates the course if it is new, adds the weekly slot and the lecturer's
    door window (the same rows the Courses page creates), so students' timetables, attendance and door access follow."""
    staff = db.get(models.User, user_id)
    if not staff or staff.role not in ("doctor", "instructor"):
        raise HTTPException(status_code=404, detail="Doctor / TA not found")
    course = None
    if p.course_id:
        course = _course(db, admin, p.course_id)
    else:
        code = (p.course_code or "").strip().upper()
        if not code:
            raise HTTPException(status_code=400, detail="choose a course or type a new course code")
        if staff.department_id is None:
            raise HTTPException(status_code=400, detail="this lecturer has no department yet: assign one first")
        course = (db.query(models.Course).filter(models.Course.department_id == staff.department_id,
                                                 func.upper(models.Course.code) == code).first())
        if course is None:
            course = models.Course(department_id=staff.department_id, code=code, name=(p.course_name or code).strip(),
                                   level=(p.year or None))
            db.add(course)
            db.flush()
            audit_service.log(db, admin, "course_create", "course", resource_id=course.course_id, resource_label=code,
                              description=f"{code} created while adding a class to {staff.email}")
        security.require_department_access(course.department, admin, db)
    add_slot(course.course_id, SlotIn(user_id=user_id, door_id=p.door_id, day_of_week=p.day_of_week,
                                      start_time=p.start_time, end_time=p.end_time, kind=p.kind, group=p.group), db, admin)
    return staff_classes(user_id, db, admin)


@router.get("/api/staff/{user_id}/classes")
def staff_classes(user_id: int, db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    staff = db.get(models.User, user_id)
    if not staff or staff.role not in ("doctor", "instructor"):
        raise HTTPException(status_code=404, detail="Doctor / TA not found")
    security.require_staff_access(staff, admin, db)
    out = []
    for sl in db.query(models.CourseSlot).filter(models.CourseSlot.lecturer_ids.isnot(None)).all():
        if str(user_id) not in (sl.lecturer_ids or "").split(","):
            continue
        c = sl.course
        out.append({"slot_id": sl.slot_id, "course_id": sl.course_id, "course_code": c.code if c else "",
                    "course_name": c.name if c else "", "day_of_week": sl.day_of_week, "day": DAYS[sl.day_of_week],
                    "start_time": sl.start_time.strftime("%H:%M"), "end_time": sl.end_time.strftime("%H:%M"),
                    "kind": sl.kind, "room": sl.door.name if sl.door else sl.room_label})
    out.sort(key=lambda x: (x["day_of_week"], x["start_time"]))
    return out


@router.delete("/api/course-schedule/{slot_id}", status_code=204)
def delete_slot(slot_id: int, db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    sl = db.get(models.CourseSlot, slot_id)
    if not sl:
        raise HTTPException(status_code=404, detail="Slot not found")
    _course(db, admin, sl.course_id)
    for uid in [int(x) for x in (sl.lecturer_ids or "").split(",") if x]:
        db.query(models.AccessWindow).filter_by(user_id=uid, course_id=sl.course_id, day_of_week=sl.day_of_week,
                                                start_time=sl.start_time, end_time=sl.end_time, reason=TAG).delete()
    db.delete(sl)
    db.commit()


@router.get("/api/course-schedule/template")
def template(admin=Depends(security.require_admin)):
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = "Schedule"
    ws.append(parser.XLSX_HEADERS)
    for c in ws[1]:
        c.font = Font(bold=True)
    ws.append(["ELE", 3, 2, "G1", "ECE301", "Signals and Systems", "Lecture", "Sunday", "09:00", "10:45", "B11-1065", "3056",
               "doctor@example.edu"])
    for col, w in zip("ABCDEFGHIJKLM", (9, 6, 6, 8, 12, 28, 10, 11, 8, 8, 14, 11, 28)):
        ws.column_dimensions[col].width = w
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": 'attachment; filename="course-schedule-template.xlsx"'})


@router.post("/api/schedule-import/preview")
async def import_preview(faculty_id: int, file: UploadFile = File(...), db: Session = Depends(get_db),
                         admin=Depends(security.require_admin)):
    """Reads a registrar timetable PDF or an Excel sheet and shows what would be created in ONE college.
    Nothing is written yet."""
    data = await file.read()
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=400, detail="File is larger than 25 MB")
    name = (file.filename or "").lower()
    errors = []
    try:
        if name.endswith(".pdf") or data[:4] == b"%PDF":
            rows = parser.parse_pdf(data)
        else:
            rows, errors = parser.parse_xlsx(data)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception:
        raise HTTPException(status_code=400, detail="Could not read this file.")
    if not rows:
        raise HTTPException(status_code=400, detail="No classes were found in this file.")
    try:
        return imp.preview(db, admin, rows, errors, faculty_id, file.filename)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


class ApplyIn(BaseModel):
    token: str
    departments: Dict[str, Union[int, str]]     # programme code -> existing department id, or a new department's name
    create_rooms: bool = True
    merges: Dict[str, str] = {}                  # same person spelled twice: alias name -> the name to keep
    create_staff: bool = True                    # create Doctor / TA accounts for the lecturers found in the file
    replace_import_id: Optional[int] = None      # delete that earlier upload's classes first (replace the file)


@router.post("/api/schedule-import/apply")
def import_apply(p: ApplyIn, db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    try:
        res = imp.apply(db, admin, p.token, p.departments, p.create_rooms, p.replace_import_id, p.create_staff, p.merges)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    audit_service.log(db, admin, "course_schedule_import", "course", resource_label="timetable file",
                      description=", ".join(f"{k}={v}" for k, v in res.items() if k != "staff_accounts"))
    return res


@router.get("/api/schedule-imports")
def list_imports(db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    allowed = security.authorized_faculty_ids(admin, db)
    out = []
    for r in db.query(models.ScheduleImport).order_by(models.ScheduleImport.created_at.desc()).all():
        if allowed is not None and r.faculty_id not in allowed:
            continue
        n = db.query(func.count()).select_from(models.CourseSlot).filter(models.CourseSlot.import_id == r.import_id).scalar()
        out.append({"import_id": r.import_id, "filename": r.filename, "faculty_id": r.faculty_id,
                    "college": r.faculty.name if r.faculty else None, "created_at": r.created_at, "classes": n})
    return out


class RemoveImportIn(BaseModel):
    remove_created: bool = False
    email: str = ""
    password: str = ""


@router.post("/api/schedule-imports/{import_id}/remove")
def delete_import(import_id: int, p: RemoveImportIn, db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    """Deletes an uploaded timetable (needs the admin's e-mail + password again). remove_created=true also deletes the
    courses, rooms and departments it created when nothing else uses them."""
    security.require_reauth(db, admin, p.email, p.password)
    try:
        res = imp.delete_import(db, admin, import_id, p.remove_created)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    audit_service.log(db, admin, "course_schedule_import_delete", "course", resource_id=import_id,
                      resource_label="timetable file", description=", ".join(f"{k}={v}" for k, v in res.items()))
    return res


# ------------------------------------------------------------------ clear a college's semester data
class ClearRequest(BaseModel):
    faculty_id: int
    scope: str = Field(pattern="^(schedule|courses|courses_all|enrollments)$")
    email: str = ""              # the signed-in admin's own credentials, required to really clear
    password: str = ""
    dry_run: bool = False


_WHY = {"student_enrollments": "student registrations", "lecture_sessions": "lectures", "attendance_reports": "attendance reports",
        "schedules": "old timetable entries", "access_windows": "door windows", "course_assignments": "lecturer assignments",
        "course_slots": "classes"}


def _course_cols(table):
    """Columns that really point at courses.course_id. `schedules.course_id` is a free-text label (a string), so
    comparing it with an integer id fails on PostgreSQL ("character varying = integer"): only integer columns count."""
    from sqlalchemy import Integer
    return [table.c[c] for c in ("course_id", "course_ref_id") if c in table.c and isinstance(table.c[c].type, Integer)]


def _usage(db, cid, skip):
    """{table: rows} of everything that still points at this course (columns course_id / course_ref_id)."""
    out = {}
    for table in models.Base.metadata.sorted_tables:
        if table.name in skip:
            continue
        n = 0
        for col in _course_cols(table):
            if table.name != "courses":
                n += db.query(func.count()).select_from(table).filter(col == cid).scalar() or 0
        if n:
            out[table.name] = n
    return out


def _purge_course_data(db, cid) -> dict:
    """Deletes everything attached to one course (registrations, lectures + their attendance, reports, old schedule
    entries, door windows, assignments, classes). Used only by scope 'courses_all'."""
    counts = {"registrations": 0, "lectures": 0}
    sess_ids = [i for (i,) in db.query(models.LectureSession.session_id).filter(models.LectureSession.course_id == cid)]
    if sess_ids:
        for t in models.Base.metadata.sorted_tables:
            if "session_id" in t.c and t.name != "lecture_sessions":
                db.execute(t.delete().where(t.c.session_id.in_(sess_ids)))
    counts["lectures"] = len(sess_ids)
    for t in models.Base.metadata.sorted_tables:
        if t.name == "courses":
            continue
        for col in _course_cols(t):
            if True:
                r = db.execute(t.delete().where(col == cid))
                if t.name == "student_enrollments":
                    counts["registrations"] += r.rowcount or 0
    return counts


@router.post("/api/schedule/clear")
def clear_semester(payload: ClearRequest, db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    """Start-of-term reset for ONE college. scope: schedule = weekly classes only; courses = classes + the courses and
    rooms that nothing else uses (kept ones are reported); enrollments = students' registrations/approvals only.
    Staff, students and past attendance are never touched. dry_run only counts."""
    fac = db.get(models.Faculty, payload.faculty_id)
    if not fac:
        raise HTTPException(status_code=404, detail="College not found")
    security.require_faculty_access(fac.faculty_id, admin, db)
    if not payload.dry_run:
        security.require_reauth(db, admin, payload.email, payload.password)
    course_ids = [c for (c,) in db.query(models.Course.course_id).join(models.Department,
                  models.Course.department_id == models.Department.department_id)
                  .filter(models.Department.faculty_id == fac.faculty_id).all()]
    out = {"classes": 0, "courses": 0, "rooms": 0, "registrations": 0, "kept": 0, "dry_run": payload.dry_run}
    if course_ids:
        slots = db.query(models.CourseSlot).filter(models.CourseSlot.course_id.in_(course_ids))
        out["classes"] = slots.count()
        enr = db.query(models.StudentEnrollment).filter(models.StudentEnrollment.course_id.in_(course_ids))
        if payload.scope == "enrollments":
            out["registrations"] = enr.count()
            out["classes"] = 0
        if not payload.dry_run:
            if payload.scope in ("schedule", "courses"):
                db.query(models.AccessWindow).filter(models.AccessWindow.course_id.in_(course_ids),
                                                     models.AccessWindow.reason == TAG).delete(synchronize_session=False)
                slots.delete(synchronize_session=False)
            if payload.scope == "enrollments":
                enr.delete(synchronize_session=False)
            db.flush()
    if payload.scope in ("courses", "courses_all"):
        # Things that only exist because of the timetable don't make a course "in use": its classes, the
        # lecturers' assignments and door windows. Registrations, attendance and anything else still block it.
        ignore = {"courses", "course_slots", "access_windows", "course_assignments"}
        everything = payload.scope == "courses_all"
        out["kept_courses"] = []
        if everything:
            out["lectures"] = 0
        if not payload.dry_run and course_ids:
            db.query(models.CourseAssignment).filter(models.CourseAssignment.course_id.in_(course_ids)).delete(
                synchronize_session=False)
            db.flush()
        created_doors = set()
        for rec in db.query(models.ScheduleImport).filter_by(faculty_id=fac.faculty_id).all():
            created_doors.update(json.loads(rec.created_doors or "[]"))
        for cid in course_ids:
            c = db.get(models.Course, cid)
            if everything:
                use = _usage(db, cid, {"courses"})
                out["registrations"] += use.get("student_enrollments", 0)
                out["lectures"] += use.get("lecture_sessions", 0)
                if not payload.dry_run:
                    _purge_course_data(db, cid)
                in_use = False
            else:
                in_use = imp._referenced(db, "course_id", cid, ignore) or imp._referenced(db, "course_ref_id", cid, set())
            if in_use:
                out["kept"] += 1
                use = _usage(db, cid, ignore)
                out["kept_courses"].append({"code": c.code, "name": c.name,
                                            "why": [f"{n} {_WHY.get(t, t.replace('_', ' '))}" for t, n in use.items()]})
            else:
                out["courses"] += 1
                if not payload.dry_run:
                    db.delete(c)
        db.flush()
        for did in created_doors:
            d = db.get(models.Door, did)
            if d is None:
                continue
            if imp._referenced(db, "door_id", did, {"doors", "course_slots"}):
                out["kept"] += 1
            else:
                out["rooms"] += 1
                if not payload.dry_run:
                    db.delete(d)
        if not payload.dry_run:
            db.query(models.ScheduleImport).filter_by(faculty_id=fac.faculty_id).delete()
    elif payload.scope == "schedule" and not payload.dry_run:
        pass
    if payload.dry_run:
        db.rollback()
    else:
        audit_service.log(db, admin, "clear_semester", "college", resource_label=fac.name,
                          description=f"scope={payload.scope} classes={out['classes']} courses={out['courses']} "
                                      f"rooms={out['rooms']} registrations={out['registrations']}")
        db.commit()
    return out
