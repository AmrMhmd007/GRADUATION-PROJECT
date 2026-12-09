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
