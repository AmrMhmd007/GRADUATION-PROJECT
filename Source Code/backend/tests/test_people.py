"""People directory: search across doctors/TAs/students, role + activation filters, staff profile, scope."""
from app import models, security

H = lambda t: {"Authorization": f"Bearer {t}"}


def _mk(db):
    f = models.Faculty(name="Eng"); db.add(f); db.flush()
    d = models.Department(faculty_id=f.faculty_id, name="ECE"); db.add(d); db.flush()
    mk = lambda n, e, r, **k: models.User(name=n, email=e, role=r, password_hash=security.hash_password("pw123456"), faculty_id=f.faculty_id, department_id=d.department_id, **k)
    doc = mk("Dr Ahmed Samy", "ahmed.samy@aiu.is", "doctor", must_change_password=True)
    ta = mk("Mona Ali", "mona.ali@aiu.is", "instructor")
    st = mk("Sara Hassan", "sara@aiu.is", "student", student_number="2026-77", study_year=2)
    db.add_all([doc, ta, st]); db.commit()
    return doc, ta, st


def test_search_filters_and_profile(client, admin_token, instructor_token, db_session):
    doc, ta, st = _mk(db_session)
    r = client.get("/api/admin/people?q=ahmed", headers=H(admin_token)).json()
    assert r["total"] == 1 and r["people"][0]["name"] == "Dr Ahmed Samy" and r["people"][0]["activated"] is False
    assert client.get("/api/admin/people?q=2026-77", headers=H(admin_token)).json()["people"][0]["role"] == "student"
    assert {p["role"] for p in client.get("/api/admin/people?role=student", headers=H(admin_token)).json()["people"]} == {"student"}
    assert client.get("/api/admin/people?activated=false", headers=H(admin_token)).json()["total"] == 1
    p = client.get(f"/api/admin/people/{doc.user_id}", headers=H(admin_token))
    assert p.status_code == 200 and p.json()["name"] == "Dr Ahmed Samy"
    assert client.get(f"/api/admin/people/{st.user_id}", headers=H(admin_token)).status_code == 404  # students use their own profile
    assert client.get("/api/admin/people", headers=H(instructor_token)).status_code in (401, 403)


def test_reset_code_for_activated_account(client, admin_token, db_session):
    _, ta, _ = _mk(db_session)
    body = {"user_ids": [ta.user_id], "reset": True}
    assert client.post("/api/admin/activation-codes", json=body, headers=H(admin_token)).status_code in (400, 403)  # no reauth
    body.update(reauth_email="admin@example.edu", reauth_password="wrong")
    assert client.post("/api/admin/activation-codes", json=body, headers=H(admin_token)).status_code == 403
    body["reauth_password"] = "admin123"
    r = client.post("/api/admin/activation-codes", json=body, headers=H(admin_token))
    assert r.status_code == 200 and len(r.json()["issued"]) == 1
    code = r.json()["issued"][0]["code"]
    login = client.post("/api/auth/login", json={"email": "mona.ali@aiu.is", "password": code})
    assert login.status_code == 200 and login.json().get("must_change_password") in (True, None)
    db_session.expire_all()
    assert db_session.get(models.User, ta.user_id).must_change_password is True


def test_template_has_no_sample_student(client, admin_token):
    import io, openpyxl
    r = client.get("/api/students/import/template", headers=H(admin_token))
    ws = openpyxl.load_workbook(io.BytesIO(r.content))["Students"]
    assert ws.max_row == 1


def test_student_list_reports_activation(client, admin_token, db_session):
    _mk(db_session)
    rows = client.get("/api/students", headers=H(admin_token)).json()
    assert {r["email"]: r["activated"] for r in rows}["sara@aiu.is"] is True


def test_student_picks_courses_from_other_years(client, db_session):
    f = models.Faculty(name="Eng2"); db_session.add(f); db_session.flush()
    d = models.Department(faculty_id=f.faculty_id, name="ECE2"); db_session.add(d); db_session.flush()
    st = models.User(name="Fail Student", email="fail@aiu.is", role="student", password_hash=security.hash_password("pw123456"),
                     faculty_id=f.faculty_id, department_id=d.department_id, study_year=5, must_change_password=False)
    c3 = models.Course(code="T301", name="Old course", level="3", department_id=d.department_id, status="active")
    c5 = models.Course(code="T501", name="Year five", level="5", department_id=d.department_id, status="active")
    db_session.add_all([st, c3, c5]); db_session.commit()
    tok = client.post("/api/auth/login", json={"email": "fail@aiu.is", "password": "pw123456"}).json()["access_token"]
    own = {c["code"] for c in client.get("/api/student/courses", headers=H(tok)).json()}
    assert own == {"T501"}                                  # nothing is registered for them; just listed
    assert {c["code"] for c in client.get("/api/student/courses?year=all", headers=H(tok)).json()} == {"T301", "T501"}
    assert not client.get("/api/student/timetable", headers=H(tok)).json()["enrollments"]
    r = client.post("/api/student/enrollments", json={"course_id": c3.course_id}, headers=H(tok))
    assert r.status_code == 201 and r.json()["status"] == "approved"   # self-registration: no admin step
    assert [e["code"] for e in client.get("/api/student/timetable", headers=H(tok)).json()["enrollments"]] == ["T301"]
