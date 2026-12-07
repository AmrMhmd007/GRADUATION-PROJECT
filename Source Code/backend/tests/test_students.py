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
