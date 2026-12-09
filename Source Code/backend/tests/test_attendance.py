"""Lecture sessions, enrollment approval, attendance, door hold and the Excel report."""
import datetime

import pytest

from app import models, security
from app.services import attendance_service as att
from app.services import face_service
from app.services.access_authorization_service import campus_local

H = lambda t: {"Authorization": f"Bearer {t}"}


def _world(db):
    f = models.Faculty(name="Eng"); db.add(f); db.flush()
    d = models.Department(faculty_id=f.faculty_id, name="ECE"); db.add(d); db.flush()
    c = models.Course(department_id=d.department_id, code="DSP", name="Signals", level="3"); db.add(c); db.flush()
    door = db.query(models.Door).first()
    doc = models.User(name="Dr Ahmed", email="dr@x.edu", role="doctor", password_hash=security.hash_password("pw123456"),
                      faculty_id=f.faculty_id, department_id=d.department_id)
    stu = models.User(name="Sara", email="s@x.edu", role="student", password_hash=security.hash_password("pw123456"),
                      faculty_id=f.faculty_id, department_id=d.department_id, student_number="S1", study_year=3)
    stu2 = models.User(name="Omar", email="o@x.edu", role="student", password_hash=security.hash_password("pw123456"),
                       faculty_id=f.faculty_id, department_id=d.department_id, student_number="S2", study_year=3)
    db.add_all([doc, stu, stu2]); db.flush()
    now = datetime.datetime.utcnow()
    local = campus_local(now)
    start = (datetime.datetime.combine(local.date(), local.time()) - datetime.timedelta(minutes=5)).time()
    end_dt = datetime.datetime.combine(local.date(), local.time()) + datetime.timedelta(minutes=60)
    if end_dt.date() != local.date():          # too close to midnight for a same-day window
        return None
    db.add(models.AccessWindow(door_id=door.door_id, user_id=doc.user_id, course_id=c.course_id, recurring=True,
                               day_of_week=local.weekday(), start_time=start, end_time=end_dt.time(),
                               reason="Timetable"))
    db.add_all([models.StudentEnrollment(student_id=stu.user_id, course_id=c.course_id, status="approved"),
                models.StudentEnrollment(student_id=stu2.user_id, course_id=c.course_id, status="pending")])
    db.commit()
    return dict(door=door, doc=doc, stu=stu, stu2=stu2, course=c, now=now)


def _verify(db, w, user, monkeypatch):
    monkeypatch.setattr(face_service, "identify", lambda db_, probe, mv: (user, 0.99, "ok"))
    monkeypatch.setattr(face_service, "validate_embedding", lambda e: e)
    return face_service.decide(db, w["door"], embedding=[0.1] * 128, quality=0.9, liveness_passed=True,
                               node_status="ok", now=w["now"])


def test_student_before_lecturer_raises_alert_and_does_not_open(db_session, monkeypatch):
    w = _world(db_session)
    if w is None:
        pytest.skip("too close to midnight for a same-day lecture window")
    r = _verify(db_session, w, w["stu"], monkeypatch)
    assert r["decision"] == "DENY" and "lecturer" in r["reason"]
    assert "hold_seconds" not in r
    assert db_session.query(models.Alert).filter_by(type="student_waiting", resolved=False).count() == 1


def test_lecturer_opens_session_hold_then_student_attendance(db_session, monkeypatch):
    w = _world(db_session)
    if w is None:
        pytest.skip("too close to midnight for a same-day lecture window")
    _verify(db_session, w, w["stu"], monkeypatch)                      # waiting alert
    r = _verify(db_session, w, w["doc"], monkeypatch)
    assert r["decision"] == "GRANT" and r["hold_seconds"] > 3000
    assert db_session.query(models.Alert).filter_by(type="student_waiting", resolved=False).count() == 0
    a = _verify(db_session, w, w["stu"], monkeypatch)
    assert a["decision"] == "ATTENDANCE" and a["attendance"] in ("present", "late")
    again = _verify(db_session, w, w["stu"], monkeypatch)
    assert again["decision"] == "ATTENDANCE"
    assert db_session.query(models.AttendanceRecord).count() == 1


def test_pending_student_is_not_recorded(db_session, monkeypatch):
    w = _world(db_session)
    if w is None:
        pytest.skip("too close to midnight for a same-day lecture window")
    _verify(db_session, w, w["doc"], monkeypatch)
    r = _verify(db_session, w, w["stu2"], monkeypatch)
    assert r["decision"] == "DENY"
    assert db_session.query(models.AttendanceRecord).count() == 0


def test_finalize_creates_absent_and_excel_for_doctor(client, db_session, monkeypatch):
    w = _world(db_session)
    if w is None:
        pytest.skip("too close to midnight for a same-day lecture window")
    _verify(db_session, w, w["doc"], monkeypatch)
    sess = db_session.query(models.LectureSession).first()
    # approve the pending student so they count as absent
    db_session.query(models.StudentEnrollment).filter_by(student_id=w["stu2"].user_id).update({"status": "approved"})
    db_session.commit()
    _verify(db_session, w, w["stu"], monkeypatch)
    assert att.finalize_due(db_session, sess.ends_at + datetime.timedelta(minutes=1)) == 1
    st = {r.student_id: r.status for r in db_session.query(models.AttendanceRecord)}
    assert st[w["stu2"].user_id] == "absent" and st[w["stu"].user_id] in ("present", "late")
    rep = db_session.query(models.AttendanceReport).one()
    assert (rep.absent_count, rep.present_count + rep.late_count) == (1, 1)
    tok = client.post("/api/auth/login", json={"email": "dr@x.edu", "password": "pw123456"}).json()["access_token"]
    lst = client.get("/api/attendance/reports", headers=H(tok)).json()
    assert len(lst) == 1 and lst[0]["absent"] == 1
    dl = client.get(f"/api/attendance/reports/{rep.report_id}/download", headers=H(tok))
    assert dl.status_code == 200 and dl.content[:2] == b"PK"
    other = client.post("/api/auth/login", json={"email": "instructor@example.edu", "password": "instructor123"}).json()["access_token"]
    assert client.get(f"/api/attendance/reports/{rep.report_id}/download", headers=H(other)).status_code == 404
    stok = client.post("/api/auth/login", json={"email": "s@x.edu", "password": "pw123456"}).json()["access_token"]
    mine = client.get("/api/student/attendance", headers=H(stok)).json()
    assert mine["summary"][0]["course"] == "DSP"
    assert client.get(f"/api/attendance/reports/{rep.report_id}/download", headers=H(stok)).status_code == 403


def test_enrollment_request_and_admin_approval(monkeypatch, client, admin_token, db_session):
    monkeypatch.setenv("STUDENT_ENROLLMENT_APPROVAL", "1")
    w = _world(db_session)
    if w is None:
        pytest.skip("too close to midnight for a same-day lecture window")
    c2 = models.Course(department_id=w["course"].department_id, code="EM", name="EM Waves", level="3"); db_session.add(c2); db_session.commit()
    stok = client.post("/api/auth/login", json={"email": "s@x.edu", "password": "pw123456"}).json()["access_token"]
    r = client.post("/api/student/enrollments", json={"course_id": c2.course_id}, headers=H(stok))
    assert r.status_code == 201 and r.json()["status"] == "pending"
    assert client.post("/api/student/enrollments", json={"course_id": c2.course_id}, headers=H(stok)).status_code == 409
    pend = client.get("/api/student-enrollments", headers=H(admin_token)).json()
    eid = [p for p in pend if p["code"] == "EM"][0]["enrollment_id"]
    assert client.post(f"/api/student-enrollments/{eid}/decision", json={"decision": "approve"},
                       headers=H(stok)).status_code == 403
    assert client.post(f"/api/student-enrollments/{eid}/decision", json={"decision": "approve"},
                       headers=H(admin_token)).json()["status"] == "approved"
    db_session.add(models.CourseSlot(course_id=w["course"].course_id, kind="lecture", day_of_week=6,
                                     start_time=datetime.time(9, 0), end_time=datetime.time(10, 45), room_label="B11-1065",
                                     group_label="G2"))
    db_session.commit()
    tt = client.get("/api/student/timetable", headers=H(stok)).json()
    assert any(l["course_code"] == "DSP" for l in tt["lectures"])
    w["stu"].student_group = "G9"; db_session.commit()          # another group's section must not show
    assert client.get("/api/student/timetable", headers=H(stok)).json()["lectures"] == []


def test_student_sees_only_courses_of_own_year_and_bulk_approve(monkeypatch, client, admin_token, db_session):
    monkeypatch.setenv("STUDENT_ENROLLMENT_APPROVAL", "1")
    w = _world(db_session)
    if w is None:
        pytest.skip("too close to midnight for a same-day lecture window")
    dep = w["course"].department_id
    db_session.add_all([models.Course(department_id=dep, code="Y5", name="Year five", level="Year 5"),
                        models.Course(department_id=dep, code="Y3B", name="Year three B", level="3rd"),
                        models.Course(department_id=dep, code="NOLVL", name="No level")])
    db_session.commit()
    stok = client.post("/api/auth/login", json={"email": "s@x.edu", "password": "pw123456"}).json()["access_token"]
    listed = client.get("/api/student/courses", headers=H(stok)).json()
    codes = {c["code"] for c in listed}
    assert codes == {"DSP", "Y3B"}
    y5 = db_session.query(models.Course).filter_by(code="Y5").first()
    assert client.post("/api/student/enrollments", json={"course_id": y5.course_id}, headers=H(stok)).status_code == 201  # other years are allowed: the student chooses manually
    b = db_session.query(models.Course).filter_by(code="Y3B").first()
    client.post("/api/student/enrollments", json={"course_id": b.course_id}, headers=H(stok))
    pend = client.get("/api/student-enrollments", headers=H(admin_token)).json()
    assert len(pend) == 3           # Omar's pending DSP + Sara's Y5 and Y3B requests
    r = client.post("/api/student-enrollments/bulk-decision",
                    json={"enrollment_ids": [p["enrollment_id"] for p in pend], "decision": "approve"}, headers=H(admin_token))
    assert r.json()["decided"] == 3
    assert client.post("/api/student-enrollments/bulk-decision", json={"enrollment_ids": [1], "decision": "approve"},
                       headers=H(stok)).status_code == 403
