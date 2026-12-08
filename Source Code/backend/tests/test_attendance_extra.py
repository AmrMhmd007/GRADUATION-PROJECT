"""Live list, manual correction (audited, keeps the sheet in step), whole-course export, at-risk flag."""
import datetime

from app import models, security

H = lambda t: {"Authorization": f"Bearer {t}"}


def _setup(db):
    f = models.Faculty(name="Eng"); db.add(f); db.flush()
    d = models.Department(faculty_id=f.faculty_id, name="ECE"); db.add(d); db.flush()
    c = models.Course(department_id=d.department_id, code="DSP", name="Signals", level="3"); db.add(c); db.flush()
    door = db.query(models.Door).first()
    mk = lambda n, e, r, **k: models.User(name=n, email=e, role=r, password_hash=security.hash_password("pw123456"), faculty_id=f.faculty_id, department_id=d.department_id, **k)
    doc, other = mk("Dr Ahmed", "dr@x.edu", "doctor"), mk("Dr Other", "o@x.edu", "doctor")
    s1, s2 = mk("Sara", "s1@x.edu", "student", student_number="S1", study_year=3), mk("Omar", "s2@x.edu", "student", student_number="S2", study_year=3)
    db.add_all([doc, other, s1, s2]); db.flush()
    for s in (s1, s2):
        db.add(models.StudentEnrollment(student_id=s.user_id, course_id=c.course_id, status="approved"))
    now = datetime.datetime.utcnow()
    ls = models.LectureSession(door_id=door.door_id, course_id=c.course_id, opener_id=doc.user_id, starts_at=now, ends_at=now + datetime.timedelta(hours=1), status="open")
    db.add(ls); db.flush()
    db.add(models.AttendanceRecord(session_id=ls.session_id, student_id=s1.user_id, status="present", recorded_at=now))
    db.commit()
    return dict(doc=doc, other=other, s1=s1, s2=s2, ls=ls, c=c)


def _login(client, email):
    return client.post("/api/auth/login", json={"email": email, "password": "pw123456"}).json()["access_token"]


def test_live_correct_export_and_visibility(client, db_session):
    w = _setup(db_session)
    t = _login(client, "dr@x.edu")
    live = client.get("/api/attendance/live", headers=H(t)).json()
    assert len(live) == 1 and live[0]["present"] == 1 and live[0]["total"] == 2
    assert {x["status"] for x in live[0]["students"]} == {"present", "pending"}
    # another doctor sees nothing and cannot correct
    t2 = _login(client, "o@x.edu")
    assert client.get("/api/attendance/live", headers=H(t2)).json() == []
    sid, stu = w["ls"].session_id, w["s2"].user_id
    assert client.put(f"/api/attendance/sessions/{sid}/students/{stu}", json={"status": "late", "reason": "camera missed"}, headers=H(t2)).status_code == 404
    # reason is mandatory
    assert client.put(f"/api/attendance/sessions/{sid}/students/{stu}", json={"status": "late", "reason": ""}, headers=H(t)).status_code == 422
    ok = client.put(f"/api/attendance/sessions/{sid}/students/{stu}", json={"status": "late", "reason": "camera missed"}, headers=H(t))
    assert ok.status_code == 200 and ok.json()["late"] == 1
    # finish the lecture, export the whole course
    w["ls"].status = "closed"; db_session.commit()
    x = client.get(f"/api/attendance/course/{w['c'].course_id}/export", headers=H(t))
    assert x.status_code == 200 and x.content[:2] == b"PK"
    assert client.get(f"/api/attendance/course/{w['c'].course_id}/export", headers=H(t2)).status_code == 404
    assert client.get("/api/attendance/my-courses", headers=H(t)).json()[0]["code"] == "DSP"


def test_at_risk_flag(client, db_session):
    w = _setup(db_session)
    now = datetime.datetime.utcnow()
    door = db_session.query(models.Door).first()
    for i in range(4):
        s = models.LectureSession(door_id=door.door_id, course_id=w["c"].course_id, opener_id=w["doc"].user_id,
                                  starts_at=now - datetime.timedelta(days=i + 1), ends_at=now - datetime.timedelta(days=i + 1, hours=-1), status="closed")
        db_session.add(s); db_session.flush()
        db_session.add(models.AttendanceRecord(session_id=s.session_id, student_id=w["s2"].user_id, status="present" if i == 0 else "absent"))
    db_session.commit()
    t = _login(client, "s2@x.edu")
    summ = client.get("/api/student/attendance", headers=H(t)).json()["summary"]
    assert summ[0]["attended_percent"] == 25 and summ[0]["at_risk"] is True
