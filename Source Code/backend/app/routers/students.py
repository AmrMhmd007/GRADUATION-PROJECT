"""Students (Academic Administration).

A student is a `User` with role='student' so that Face ID enrollment, door
decisions and timetable logic work unchanged. Students sign in to their own portal only
(every other route refuses a student session, see security.get_current_user); the admin sets an initial
password that the student must change at first sign-in.

Scope: every endpoint is admin-only and honours college/department admin scope.
"""
import io
import re
import secrets
import string
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import models, schemas, security
from ..database import get_db
from ..services import audit_service

router = APIRouter(prefix="/api/students", tags=["students"])


def _validate_org(db, admin, faculty_id, department_id):
    if not db.get(models.Faculty, faculty_id):
        raise HTTPException(status_code=404, detail="College not found")
    security.require_faculty_access(faculty_id, admin, db)
    dept = db.get(models.Department, department_id)
    if not dept:
        raise HTTPException(status_code=404, detail="Department not found")
    if dept.faculty_id != faculty_id:
        raise HTTPException(status_code=400, detail="Department doesn't belong to that college")
    security.require_department_access(dept, admin, db)


def _year(v):
    if v is not None and not (1 <= v <= 7):
        raise HTTPException(status_code=400, detail="study_year must be between 1 and 7")


def _get(db, admin, user_id):
    s = db.get(models.User, user_id)
    if not s or s.role != "student":
        raise HTTPException(status_code=404, detail="Student not found")
    security.require_staff_access(s, admin, db)
    return s


@router.get("", response_model=List[schemas.StudentOut])
def list_students(faculty_id: Optional[int] = None, department_id: Optional[int] = None,
                  study_year: Optional[int] = None, q: Optional[str] = None,
                  db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    query = db.query(models.User).filter(models.User.role == "student")
    allowed = security.authorized_faculty_ids(admin, db)
    if allowed is not None:
        query = query.filter(models.User.faculty_id.in_(allowed))
    if faculty_id is not None:
        security.require_faculty_access(faculty_id, admin, db)
        query = query.filter(models.User.faculty_id == faculty_id)
    if department_id is not None:
        query = query.filter(models.User.department_id == department_id)
    if study_year is not None:
        query = query.filter(models.User.study_year == study_year)
    if q:
        like = f"%{q.strip()}%"
        query = query.filter(models.User.name.ilike(like) | models.User.student_number.ilike(like)
                             | models.User.email.ilike(like))
    return query.order_by(models.User.name).limit(1000).all()


@router.post("", response_model=schemas.StudentOut, status_code=201)
def create_student(payload: schemas.StudentCreate, db: Session = Depends(get_db),
                   admin=Depends(security.require_admin)):
    _validate_org(db, admin, payload.faculty_id, payload.department_id)
    _year(payload.study_year)
    if not payload.name.strip() or not payload.student_number.strip():
        raise HTTPException(status_code=400, detail="name and student_number are required")
    if len(payload.password) < 8:
        raise HTTPException(status_code=400, detail="Initial password must be at least 8 characters")
    if db.query(models.User).filter(models.User.email == payload.email).first():
        raise HTTPException(status_code=409, detail=f"A user with email '{payload.email}' already exists")
    if db.query(models.User).filter(models.User.student_number == payload.student_number).first():
        raise HTTPException(status_code=409, detail=f"Student number '{payload.student_number}' is already in use")
    s = models.User(name=payload.name.strip(), email=payload.email, role="student",
                    password_hash=security.hash_password(payload.password), must_change_password=True,
                    faculty_id=payload.faculty_id, department_id=payload.department_id,
                    student_number=payload.student_number.strip(), study_year=payload.study_year,
                    student_group=(payload.student_group or "").strip().upper() or None)
    db.add(s)
    db.commit()
    db.refresh(s)
    audit_service.log(db, actor=admin, action="create", resource_type="student", resource_id=s.user_id,
                      resource_label=f"{s.name} ({s.student_number})", description=f"year={s.study_year}")
    return s


@router.put("/{user_id}", response_model=schemas.StudentOut)
def update_student(user_id: int, payload: schemas.StudentUpdate, db: Session = Depends(get_db),
                   admin=Depends(security.require_admin)):
    s = _get(db, admin, user_id)
    data = payload.model_dump(exclude_unset=True)
    fac = data.get("faculty_id", s.faculty_id)
    dep = data.get("department_id", s.department_id)
    if "faculty_id" in data or "department_id" in data:
        _validate_org(db, admin, fac, dep)
    if "study_year" in data:
        _year(data["study_year"])
    if "status" in data and data["status"] not in ("active", "inactive"):
        raise HTTPException(status_code=400, detail="status must be 'active' or 'inactive'")
    if "email" in data and data["email"] != s.email and \
            db.query(models.User).filter(models.User.email == data["email"]).first():
        raise HTTPException(status_code=409, detail="Email already in use")
    if "student_number" in data and data["student_number"] != s.student_number and \
            db.query(models.User).filter(models.User.student_number == data["student_number"]).first():
        raise HTTPException(status_code=409, detail="Student number already in use")
    if "student_group" in data:
        data["student_group"] = (data["student_group"] or "").strip().upper() or None
    for k, v in data.items():
        setattr(s, k, v)
    db.commit()
    db.refresh(s)
    audit_service.log(db, actor=admin, action="update", resource_type="student", resource_id=s.user_id,
                      resource_label=s.name, description=",".join(sorted(data)))
    return s


class BulkStatus(BaseModel):
    user_ids: List[int]
    status: Literal["active", "inactive"]


@router.post("/bulk-status")
def bulk_status(p: BulkStatus, db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    """Activate or deactivate several students at once (only ones inside the admin's scope)."""
    n = 0
    for uid in p.user_ids[:500]:
        s = db.get(models.User, uid)
        if not s or s.role != "student" or not security.is_staff_authorized(s, admin, db):
            continue
        s.status = p.status
        n += 1
    db.commit()
    audit_service.log(db, actor=admin, action="update", resource_type="student", resource_label=f"{n} student(s)",
                      description=f"bulk status -> {p.status}")
    return {"updated": n}


@router.get("/{user_id}/profile")
def student_profile(user_id: int, db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    """Everything about one student in one place: details, courses and their status, attendance per course,
    Face ID status and the latest recorded actions about this account."""
    s = _get(db, admin, user_id)
    enr = db.query(models.StudentEnrollment).filter_by(student_id=user_id).all()
    per = {}
    for r, ls in (db.query(models.AttendanceRecord, models.LectureSession)
                  .join(models.LectureSession, models.LectureSession.session_id == models.AttendanceRecord.session_id)
                  .filter(models.AttendanceRecord.student_id == user_id, models.LectureSession.status == "closed")):
        c = per.setdefault(ls.course.code if ls.course else "-", {"course": ls.course.code if ls.course else "-", "present": 0, "late": 0, "absent": 0})
        c[r.status] += 1
    for c in per.values():
        t = c["present"] + c["late"] + c["absent"]
        c["attended_percent"] = round(100 * (c["present"] + c["late"]) / t) if t else None
    face = None
    try:
        from ..services import face_service
        face = face_service.face_status(db, user_id)
    except Exception:  # noqa: BLE001
        face = None
    logs = (db.query(models.AuditLog)
            .filter(((models.AuditLog.resource_id == user_id) & models.AuditLog.resource_type.in_(["student", "user", "face"]))
                    | (models.AuditLog.actor_user_id == user_id))
            .order_by(models.AuditLog.timestamp.desc()).limit(25).all())
    return {
        "user_id": s.user_id, "name": s.name, "email": s.email, "student_number": s.student_number, "study_year": s.study_year,
        "student_group": s.student_group, "status": s.status, "department": s.department.name if s.department else None,
        "activated": not s.must_change_password, "created_at": s.created_at,
        "courses": [{"code": e.course.code, "name": e.course.name, "status": e.status, "note": e.decision_note} for e in enr],
        "attendance": list(per.values()), "face": face,
        "history": [{"when": l.timestamp, "who": l.actor_email, "action": l.action, "what": l.resource_label, "note": l.description} for l in logs],
    }


@router.delete("/{user_id}", status_code=204)
def delete_student(user_id: int, db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    s = _get(db, admin, user_id)
    label = f"{s.name} ({s.student_number})"
    uid = s.user_id
    # Face templates and the person's own rows go with the account; history rows
    # (access events, alerts, RFID credentials) are kept but detached.
    db.query(models.FaceCredential).filter(models.FaceCredential.user_id == uid).delete()
    db.query(models.AccessWindow).filter(models.AccessWindow.user_id == uid).delete()
    db.query(models.CourseAssignment).filter(models.CourseAssignment.user_id == uid).delete()
    db.query(models.Credential).filter(models.Credential.user_id == uid).update({"user_id": None})
    db.query(models.AccessEvent).filter(models.AccessEvent.user_id == uid).update({"user_id": None})
    db.query(models.Alert).filter(models.Alert.requested_by == uid).update({"requested_by": None})
    db.delete(s)
    db.commit()
    audit_service.log(db, actor=admin, action="delete", resource_type="student", resource_id=user_id,
                      resource_label=label)
    return Response(status_code=204)


# ------------------------------------------------------------------ Excel import
IMPORT_HEADERS = ["Name", "Email", "Student ID", "Password", "College", "Department", "Year", "Group"]


@router.get("/import/template")
def import_template(admin=Depends(security.require_admin)):
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = "Students"
    ws.append(IMPORT_HEADERS)
    for c in ws[1]:
        c.font = Font(bold=True)
    help_ws = wb.create_sheet("How to fill")
    for line in ("One student per row in the 'Students' sheet, starting at row 2. This template has no sample data.",
                 "Name, Email, Student ID are required. College/Department must match existing names. Year: 1-5.",
                 "Leave Password empty: a random activation code is generated for each student and shown once after import.",
                 "Every student must change the password at first sign-in."):
        help_ws.append([line])
    help_ws.column_dimensions["A"].width = 110
    for col, w in zip("ABCDEFGH", (24, 30, 12, 14, 24, 30, 6, 8)):
        ws.column_dimensions[col].width = w
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": 'attachment; filename="students-import-template.xlsx"'})


def _random_password():
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(10))


@router.post("/import")
async def import_students(file: UploadFile = File(...), db: Session = Depends(get_db),
                          admin=Depends(security.require_admin)):
    """Bulk-creates students from an .xlsx (header row, any order). Required: Name, Student ID, College,
    Department, Year. Optional: Email (<student id>@aiu.is if blank), Password (random if blank), Group.
    Everyone must change their password at first sign-in; generated passwords are returned once."""
    if not (file.filename or "").lower().endswith((".xlsx", ".xlsm")):
        raise HTTPException(status_code=400, detail="Please upload an .xlsx (Excel) file")
    from openpyxl import load_workbook
    data = await file.read()
    try:
        rows = list(load_workbook(io.BytesIO(data), data_only=True, read_only=True).active.iter_rows(values_only=True))
    except Exception:
        raise HTTPException(status_code=400, detail="Couldn't read that file — is it a valid .xlsx?")
    if not rows:
        raise HTTPException(status_code=400, detail="That sheet is empty")
    header = [str(c).strip().lower() if c is not None else "" for c in rows[0]]

    def col(*names):
        return next((i for i, h in enumerate(header) if h in names), None)

    c_name, c_email, c_id, c_pw = col("name", "full name"), col("email"), col("student id", "id", "student_id"), col("password")
    c_fac, c_dept, c_year, c_grp = col("college", "faculty"), col("department", "dept"), col("year", "study year", "level"), col("group")
    if None in (c_name, c_id, c_fac, c_dept, c_year):
        raise HTTPException(status_code=400, detail="Sheet needs Name, Student ID, College, Department and Year columns. "
                                                    "Download the template.")

    def cell(row, i):
        if i is None or i >= len(row) or row[i] is None:
            return None
        v = row[i]
        if isinstance(v, float) and v.is_integer():
            v = int(v)
        return str(v).strip() or None

    emails = {e.lower() for (e,) in db.query(models.User.email).all()}
    numbers = {n for (n,) in db.query(models.User.student_number).filter(models.User.student_number.isnot(None)).all()}
    faculties = {f.name.lower(): f for f in db.query(models.Faculty).all()}
    created, skipped, errors = [], [], []
    for n, row in enumerate(rows[1:], start=2):
        if not any(c not in (None, "") for c in row):
            continue
        name, sid = cell(row, c_name), cell(row, c_id)
        if not name or not sid:
            errors.append(f"Row {n}: name and student ID are required — skipped")
            continue
        email = (cell(row, c_email) or f"{sid}@aiu.is").lower()
        if email in emails or sid in numbers:
            skipped.append(f"Row {n}: '{sid}' / '{email}' already exists — skipped")
            continue
        fac = faculties.get((cell(row, c_fac) or "").lower())
        if fac is None:
            errors.append(f"Row {n}: college '{cell(row, c_fac)}' not found — skipped")
            continue
        try:
            security.require_faculty_access(fac.faculty_id, admin, db)
        except HTTPException:
            errors.append(f"Row {n}: not authorized for college '{fac.name}' — skipped")
            continue
        key = (cell(row, c_dept) or "").lower()
        dept = next((d for d in db.query(models.Department).filter(models.Department.faculty_id == fac.faculty_id)
                     if key in {d.name.lower(), (d.code or "").lower()}), None)
        if dept is None:
            errors.append(f"Row {n}: department '{cell(row, c_dept)}' not found in '{fac.name}' — skipped")
            continue
        try:
            security.require_department_access(dept, admin, db)
        except HTTPException:
            errors.append(f"Row {n}: not authorized for department '{dept.name}' — skipped")
            continue
        try:
            year = int(re.search(r"\d+", cell(row, c_year) or "").group())
            if not 1 <= year <= 7:
                raise ValueError
        except (AttributeError, ValueError):
            errors.append(f"Row {n}: Year must be a number from 1 to 7 — skipped")
            continue
        password = cell(row, c_pw) or _random_password()
        if len(password) < 8:
            errors.append(f"Row {n}: password must be at least 8 characters — skipped")
            continue
        db.add(models.User(name=name, email=email, role="student", password_hash=security.hash_password(password),
                           must_change_password=True, faculty_id=fac.faculty_id, department_id=dept.department_id,
                           student_number=sid, study_year=year, student_group=(cell(row, c_grp) or "").upper() or None))
        emails.add(email)
        numbers.add(sid)
        created.append({"name": name, "email": email, "password": password, "student_id": sid})
    db.commit()
    audit_service.log(db, admin, "bulk_import", "student", resource_label=file.filename,
                      description=f"{len(created)} created, {len(skipped)} skipped, {len(errors)} errors")
    return {"created": created, "skipped": skipped, "errors": errors}
