"""Students (Academic Administration): CRUD, scope, no dashboard login, Face ID listing."""
from app import models, security


def _hdr(t):
    return {"Authorization": f"Bearer {t}"}


def _org(db):
    f = models.Faculty(name="Engineering")
    db.add(f); db.flush()
    d = models.Department(faculty_id=f.faculty_id, name="ECE")
    d2 = models.Department(faculty_id=f.faculty_id, name="CSE")
    db.add_all([d, d2]); db.commit()
    return f.faculty_id, d.department_id, d2.department_id


def _body(f, d, **kw):
    b = dict(name="Sara Ali", email="sara@student.edu", student_number="2026001",
             faculty_id=f, department_id=d, study_year=3, password="initial-pass-1")
    b.update(kw)
    return b


def test_create_list_filter_update_delete(client, admin_token, db_session):
    f, d, d2 = _org(db_session)
    r = client.post("/api/students", json=_body(f, d), headers=_hdr(admin_token))
    assert r.status_code == 201, r.text
    sid = r.json()["user_id"]
    assert r.json()["study_year"] == 3 and r.json()["department_name"] == "ECE"
    client.post("/api/students", json=_body(f, d2, email="b@student.edu", student_number="2026002",
                                            study_year=1, name="Omar"), headers=_hdr(admin_token))
    assert len(client.get("/api/students", headers=_hdr(admin_token)).json()) == 2
    assert len(client.get(f"/api/students?department_id={d}", headers=_hdr(admin_token)).json()) == 1
    assert len(client.get("/api/students?study_year=1", headers=_hdr(admin_token)).json()) == 1
    assert len(client.get("/api/students?q=2026002", headers=_hdr(admin_token)).json()) == 1
    u = client.put(f"/api/students/{sid}", json={"study_year": 4, "department_id": d2}, headers=_hdr(admin_token))
    assert u.status_code == 200 and u.json()["study_year"] == 4 and u.json()["department_name"] == "CSE"
    assert client.delete(f"/api/students/{sid}", headers=_hdr(admin_token)).status_code == 204
    assert len(client.get("/api/students", headers=_hdr(admin_token)).json()) == 1


def test_validation_and_duplicates(client, admin_token, db_session):
    f, d, _ = _org(db_session)
    h = _hdr(admin_token)
    assert client.post("/api/students", json=_body(f, d, study_year=9), headers=h).status_code == 400
    assert client.post("/api/students", json=_body(f, 9999), headers=h).status_code == 404
    assert client.post("/api/students", json=_body(f, d), headers=h).status_code == 201
    assert client.post("/api/students", json=_body(f, d, student_number="X"), headers=h).status_code == 409
    assert client.post("/api/students", json=_body(f, d, email="z@x.edu"), headers=h).status_code == 409


def test_department_must_belong_to_college(client, admin_token, db_session):
    f, d, _ = _org(db_session)
    other = models.Faculty(name="Medicine"); db_session.add(other); db_session.commit()
    r = client.post("/api/students", json=_body(other.faculty_id, d), headers=_hdr(admin_token))
    assert r.status_code == 400


def test_student_can_login_but_only_reach_portal(client, admin_token, db_session):
    f, d, _ = _org(db_session)
    client.post("/api/students", json=_body(f, d), headers=_hdr(admin_token))
    r = client.post("/api/auth/login", json={"email": "sara@student.edu", "password": "initial-pass-1"})
    assert r.status_code == 200
    h = _hdr(r.json()["access_token"])
    assert client.get("/api/users/me", headers=h).status_code == 200
    assert client.get("/api/face/me", headers=h).status_code == 200
    assert client.get("/api/student/timetable", headers=h).status_code == 200
    assert client.get("/api/users/me", headers=h).json()["must_change_password"] is True
    assert client.patch("/api/users/me/password", headers=h,
                        json={"current_password": "initial-pass-1", "new_password": "My-new-pass-22"}).status_code == 204
    for path in ("/api/doors", "/api/students", "/api/staff", "/api/alerts", "/api/users", "/api/attendance/reports"):
        assert client.get(path, headers=h).status_code == 403, path


def test_admin_only_and_not_in_staff_list(client, admin_token, instructor_token, db_session):
    f, d, _ = _org(db_session)
    assert client.get("/api/students", headers=_hdr(instructor_token)).status_code == 403
    client.post("/api/students", json=_body(f, d), headers=_hdr(admin_token))
    staff = client.get("/api/staff", headers=_hdr(admin_token)).json()
    assert all(s["role"] != "student" for s in staff)


def test_scoped_admin_sees_only_own_college(client, db_session):
    f, d, _ = _org(db_session)
    other = models.Faculty(name="Medicine"); db_session.add(other); db_session.flush()
    od = models.Department(faculty_id=other.faculty_id, name="Anat"); db_session.add(od); db_session.commit()
    adm = db_session.query(models.User).filter_by(role="admin").first()
    db_session.add(models.AdminScope(user_id=adm.user_id, faculty_id=f)); db_session.commit()
    tok = client.post("/api/auth/login", json={"email": "admin@example.edu", "password": "admin123"}).json()["access_token"]
    assert client.post("/api/students", json=_body(f, d), headers=_hdr(tok)).status_code == 201
    assert client.post("/api/students", json=_body(other.faculty_id, od.department_id, email="m@x.edu",
                                                   student_number="M1"), headers=_hdr(tok)).status_code == 403


def test_students_listed_for_face_enrollment(client, admin_token, db_session):
    f, d, _ = _org(db_session)
    client.post("/api/students", json=_body(f, d), headers=_hdr(admin_token))
    rows = client.get("/api/face/users", headers=_hdr(admin_token)).json()
    assert any(r["role"] == "student" for r in rows)


def _xl(rows):
    import io, openpyxl
    wb = openpyxl.Workbook()
    for r in rows:
        wb.active.append(r)
    b = io.BytesIO(); wb.save(b); return b.getvalue()


def test_students_excel_import(client, admin_token, db_session):
    f, d, _ = _org(db_session)
    h = _hdr(admin_token)
    t = client.get("/api/students/import/template", headers=h)
    assert t.status_code == 200 and t.content[:2] == b"PK"
    data = _xl([["Name", "Email", "Student ID", "Password", "College", "Department", "Year", "Group"],
                ["Mona Hassan", "", "22100001", "", "Engineering", "ECE", 3, "g2"],
                ["Omar Said", "omar@x.edu", "22100002", "Strong-pass-1", "Engineering", "CSE", "Year 4", ""],
                ["Bad Dept", "", "22100003", "", "Engineering", "Nope", 3, ""],
                ["Bad Year", "", "22100004", "", "Engineering", "ECE", 9, ""],
                ["Dup ID", "", "22100001", "", "Engineering", "ECE", 3, ""]])
    r = client.post("/api/students/import", files={"file": ("s.xlsx", data, "application/octet-stream")}, headers=h)
    assert r.status_code == 200, r.text
    j = r.json()
    assert len(j["created"]) == 2 and len(j["errors"]) == 2 and len(j["skipped"]) == 1
    assert j["created"][0]["email"] == "22100001@aiu.is" and len(j["created"][0]["password"]) >= 8
    rows = {s["student_number"]: s for s in client.get("/api/students", headers=h).json()}
    assert rows["22100001"]["student_group"] == "G2" and rows["22100002"]["study_year"] == 4
    login = client.post("/api/auth/login", json={"email": "omar@x.edu", "password": "Strong-pass-1"})
    assert login.status_code == 200
    assert client.get("/api/users/me", headers=_hdr(login.json()["access_token"])).json()["must_change_password"] is True
    assert client.post("/api/students/import", files={"file": ("s.xlsx", b"nope", "application/octet-stream")},
                       headers=h).status_code == 400


def test_staff_excel_import_with_department_and_ids(client, admin_token, db_session):
    f, d, _ = _org(db_session)
    h = _hdr(admin_token)
    t = client.get("/api/users/import/template?role=doctor", headers=h)
    assert t.status_code == 200 and t.content[:2] == b"PK"
    data = _xl([["Name", "Email", "Staff ID", "Password", "College", "Department", "Title", "Phone"],
                ["Dr Nada", "nada@x.edu", "D-1", "", "Engineering", "ECE", "Professor", "0100"],
                ["Eng Karim", "", "T-2", "Strong-pass-1", "Engineering", "Nowhere", "", ""],
                ["Eng Lina", "lina@x.edu", "T-3", "", "Engineering", "CSE", "Wizard", ""]])
    r = client.post("/api/users/import", data={"role": "doctor"},
                    files={"file": ("s.xlsx", data, "application/octet-stream")}, headers=h)
    assert r.status_code == 200, r.text
    j = r.json()
    assert len(j["created"]) == 1 and len(j["errors"]) == 2 and j["created"][0]["staff_id"] == "D-1"
    u = db_session.query(models.User).filter_by(email="nada@x.edu").one()
    assert (u.department_id, u.staff_id, u.academic_title, u.phone, u.must_change_password) == (d, "D-1", "Professor", "0100", True)


def test_admin_inbox_counts(client, admin_token, db_session):
    from app import models, security
    f, d, _ = _org(db_session)
    st = models.User(name="Waiting Student", email="w@x.edu", role="student", password_hash=security.hash_password("pw123456"),
                     faculty_id=f, department_id=d, study_year=2, student_number="9001")
    nu = models.User(name="New Doc", email="nd@x.edu", role="doctor", password_hash=security.hash_password("pw123456"),
                     faculty_id=f, department_id=d, must_change_password=True)
    db_session.add_all([st, nu]); db_session.flush()
    c = models.Course(code="Z1", name="Z", department_id=d); db_session.add(c); db_session.flush()
    db_session.add(models.StudentEnrollment(student_id=st.user_id, course_id=c.course_id, status="pending"))
    db_session.commit()
    j = client.get("/api/admin/inbox", headers=_hdr(admin_token)).json()
    assert j["counts"]["enrollments"] == 1 and j["enrollments"][0]["courses"] == ["Z1"]
    assert j["counts"]["not_activated"] >= 1 and any(x["email"] == "nd@x.edu" for x in j["not_activated"])
    assert j["total"] == 1


def test_admin_overview_and_setup_steps(client, admin_token, db_session):
    j = client.get("/api/admin/overview", headers=_hdr(admin_token)).json()
    assert {s["key"] for s in j["steps"]} == {"org", "timetable", "staff", "invite", "door"}
    f, d, _ = _org(db_session)
    j2 = client.get("/api/admin/overview", headers=_hdr(admin_token)).json()
    assert j2["colleges"] >= 1 and [s for s in j2["steps"] if s["key"] == "org"][0]["done"] is True
    assert j2["attendance_rate_week"] is None and j2["setup_done"] is False


def test_issue_activation_codes_then_activate(client, admin_token, db_session):
    f, d, _ = _org(db_session)
    r = client.post("/api/students", json=_body(f, d), headers=_hdr(admin_token))
    assert r.status_code == 201
    out = client.post("/api/admin/activation-codes", json={}, headers=_hdr(admin_token)).json()["issued"]
    assert len(out) == 1 and len(out[0]["code"]) == 8
    ok = client.post("/api/auth/login", json={"email": out[0]["email"], "password": out[0]["code"]})
    assert ok.status_code == 200
    # a second issue invalidates the first code
    out2 = client.post("/api/admin/activation-codes", json={"user_ids": [out[0]["user_id"]]}, headers=_hdr(admin_token)).json()["issued"]
    assert client.post("/api/auth/login", json={"email": out[0]["email"], "password": out[0]["code"]}).status_code in (400, 401, 403)
    assert client.post("/api/auth/login", json={"email": out[0]["email"], "password": out2[0]["code"]}).status_code == 200


def test_activation_expiry_sent_flag_and_health_backup(client, admin_token, db_session):
    import datetime
    f, d, _ = _org(db_session)
    client.post("/api/students", json=_body(f, d), headers=_hdr(admin_token))
    out = client.post("/api/admin/activation-codes", json={"expires_days": 1}, headers=_hdr(admin_token)).json()["issued"]
    uid, email, code = out[0]["user_id"], out[0]["email"], out[0]["code"]
    rows = client.get("/api/admin/inbox", headers=_hdr(admin_token)).json()["not_activated"]
    assert rows[0]["sent_at"] is None and rows[0]["expired"] is False and rows[0]["expires_at"]
    assert client.post("/api/admin/activation-codes/mark-sent", json={"user_ids": [uid]}, headers=_hdr(admin_token)).json()["updated"] == 1
    assert client.get("/api/admin/inbox", headers=_hdr(admin_token)).json()["not_activated"][0]["sent_at"]
    u = db_session.get(models.User, uid)
    u.activation_expires_at = datetime.datetime.utcnow() - datetime.timedelta(minutes=1)
    db_session.commit()
    r = client.post("/api/auth/login", json={"email": email, "password": code})
    assert r.status_code == 403 and "expired" in r.json()["detail"]
    h = client.get("/api/admin/health", headers=_hdr(admin_token)).json()
    assert {c["key"] for c in h["checks"]} >= {"db", "accounts", "backup"}
    bad = client.post("/api/admin/backup", json={"email": "admin@example.edu", "password": "wrong"}, headers=_hdr(admin_token))
    assert bad.status_code in (401, 403)


import pytest as _pytest
from app.database import engine as _engine


@_pytest.mark.skipif(_engine.dialect.name != "sqlite", reason="file backup is SQLite-only (PostgreSQL uses pg_dump)")
def test_backup_download_works(client, admin_token, tmp_path, monkeypatch):
    from app.routers import system_admin
    monkeypatch.setattr(system_admin, "BACKUP_DIR", str(tmp_path))
    r = client.post("/api/admin/backup", json={"email": "admin@example.edu", "password": "admin123"}, headers=_hdr(admin_token))
    assert r.status_code == 200, r.text
    assert r.content[:15] == b"SQLite format 3"


def test_bulk_status_profile_and_reject_reason(client, admin_token, db_session):
    f, d, _ = _org(db_session)
    sid = client.post("/api/students", json=_body(f, d), headers=_hdr(admin_token)).json()["user_id"]
    sid2 = client.post("/api/students", json=_body(f, d, email="b@student.edu", student_number="2026002"), headers=_hdr(admin_token)).json()["user_id"]
    r = client.post("/api/students/bulk-status", json={"user_ids": [sid, sid2], "status": "inactive"}, headers=_hdr(admin_token))
    assert r.json()["updated"] == 2
    assert all(s["status"] == "inactive" for s in client.get("/api/students", headers=_hdr(admin_token)).json())
    p = client.get(f"/api/students/{sid}/profile", headers=_hdr(admin_token))
    assert p.status_code == 200 and p.json()["name"] == "Sara Ali" and p.json()["status"] == "inactive"
    course = models.Course(department_id=d, code="DSP", name="Signals", level="3"); db_session.add(course); db_session.commit()
    e = models.StudentEnrollment(student_id=sid, course_id=course.course_id, status="pending"); db_session.add(e); db_session.commit()
    out = client.post(f"/api/student-enrollments/{e.enrollment_id}/decision", json={"decision": "reject", "note": "Prerequisite missing"}, headers=_hdr(admin_token))
    assert out.status_code == 200
    db_session.expire_all()
    assert db_session.get(models.StudentEnrollment, e.enrollment_id).decision_note == "Prerequisite missing"
    prof = client.get(f"/api/students/{sid}/profile", headers=_hdr(admin_token)).json()
    assert prof["courses"][0]["note"] == "Prerequisite missing"
