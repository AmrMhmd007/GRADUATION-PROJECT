"""Course schedule: manual slots, Excel/PDF import preview + apply."""
import io

from openpyxl import Workbook

from app import models, security
from app.services import schedule_parser as parser

H = lambda t: {"Authorization": f"Bearer {t}"}
ADMIN_EMAIL, ADMIN_PW = "admin@example.edu", "admin123"
CRED = {"email": ADMIN_EMAIL, "password": ADMIN_PW}
PDF = "/sessions/great-sleepy-rubin/mnt/uploads/Engineering Sched Fall 2026 - 4.pdf"


def _setup(db):
    f = models.Faculty(name="Eng"); db.add(f); db.flush()
    d = models.Department(faculty_id=f.faculty_id, name="Electronics and Communication", code="ELE"); db.add(d); db.flush()
    c = models.Course(department_id=d.department_id, code="ECE301", name="DSP", level="3", semester="Fall")
    db.add(c)
    doc = models.User(name="Dr A", email="dr@x.edu", role="doctor", password_hash=security.hash_password("pw123456"))
    db.add(doc); db.commit()
    return c, doc, db.query(models.Door).first(), d


def _xlsx(rows):
    wb = Workbook(); ws = wb.active
    ws.append(parser.XLSX_HEADERS)
    for r in rows:
        ws.append(r)
    b = io.BytesIO(); wb.save(b); return b.getvalue()


def test_add_list_delete_slot(client, admin_token, db_session):
    c, doc, door, _ = _setup(db_session)
    body = {"user_id": doc.user_id, "door_id": door.door_id, "day_of_week": 6, "start_time": "09:00", "end_time": "10:30"}
    r = client.post(f"/api/courses/{c.course_id}/schedule", json=body, headers=H(admin_token))
    assert r.status_code == 201 and r.json()[0]["day"] == "Sunday" and r.json()[0]["lecturer"] == "Dr A"
    assert db_session.query(models.AccessWindow).filter_by(course_id=c.course_id).count() == 1
    assert client.post(f"/api/courses/{c.course_id}/schedule", json=body, headers=H(admin_token)).status_code == 400
    assert client.post(f"/api/courses/{c.course_id}/schedule", json={**body, "start_time": "11:00", "end_time": "10:00"},
                       headers=H(admin_token)).status_code == 400
    assert client.delete(f"/api/course-schedule/{r.json()[0]['slot_id']}", headers=H(admin_token)).status_code == 204
    assert client.get(f"/api/courses/{c.course_id}/schedule", headers=H(admin_token)).json() == []
    assert db_session.query(models.AccessWindow).filter_by(course_id=c.course_id).count() == 0


def test_excel_preview_apply_and_idempotent(client, admin_token, instructor_token, db_session):
    c, doc, door, dept = _setup(db_session)
    fid = dept.faculty_id
    t = client.get("/api/course-schedule/template", headers=H(admin_token))
    assert t.status_code == 200 and t.content[:2] == b"PK"
    data = _xlsx([["ELE", 3, 2, "G1", "ECE301", "DSP", "Lecture", "Sunday", "09:00", "10:45", door.code, "3056", ""],
                  ["ELE", 3, 2, "G1", "ECE302", "Circuits", "Lab", "Tue", "11:00", "12:30", "B11-1065 | B11-1066", "3057", ""],
                  ["MEC", 3, 2, "G1", "MEC301", "Thermo", "Lecture", "Mon", "09:00", "10:45", "B08-2100", "3058", ""],
                  ["ELE", 3, 2, "G1", "ECE301", "DSP", "Funday", "Monday", "10:00", "09:00", door.code, "", ""]])
    files = {"file": ("s.xlsx", data, "application/octet-stream")}
    pv = client.post(f"/api/schedule-import/preview?faculty_id={fid}", files=files, headers=H(admin_token))
    assert pv.status_code == 200, pv.text
    j = pv.json()
    progs = {p["program"]: p for p in j["programs"]}
    assert j["rows"] == 3 and len(j["errors"]) == 1 and j["college"] == "Eng"
    assert progs["ELE"]["department_id"] == dept.department_id and progs["MEC"]["new_name"] == "Mechanical Engineering"
    kinds = {r["room"]: r["type"] for r in j["rooms"]}
    assert kinds["B11-1065"] == "lab" and kinds["B08-2100"] == "lecture"
    body = {"token": j["token"], "departments": {"ELE": dept.department_id, "MEC": "Mechanical Engineering"}}
    r = client.post("/api/schedule-import/apply", json=body, headers=H(admin_token))
    assert r.status_code == 200, r.text
    assert {k: v for k, v in r.json().items() if k not in ("import_id", "staff_accounts", "staff_created", "staff_matched", "access_windows", "buildings_created", "course_assignments")} == {
        "departments_created": 1, "courses_created": 2, "rooms_created": 3, "slots_created": 3, "slots_skipped": 0}
    assert db_session.query(models.Door).filter_by(code="B11-1065").first().name == "Lab B11-1065"
    d = db_session.query(models.Door).filter_by(code="B11-1065").first()
    assert (d.building, d.floor) == ("B11", "1")
    assert {b.name for b in db_session.query(models.Building).all()} >= {"B11", "B08"}
    assert {b["building"]: b["rooms"] for b in j["buildings"]}["B11"] >= 1
    assert db_session.query(models.Course).filter_by(code="ECE301").first().semester == "3"      # term number as written
    assert db_session.query(models.Course).filter_by(code="ECE301").first().level == "2"
    summ = client.get("/api/course-schedule/summary", headers=H(admin_token)).json()
    assert summ[str(db_session.query(models.Course).filter_by(code="ECE302").first().course_id)] == {"lab": 1}
    assert db_session.query(models.Department).filter_by(name="Mechanical Engineering", faculty_id=fid).count() == 1
    again = client.post(f"/api/schedule-import/preview?faculty_id={fid}", files=files, headers=H(admin_token)).json()
    r2 = client.post("/api/schedule-import/apply", json={**body, "token": again["token"]}, headers=H(admin_token)).json()
    assert r2["slots_created"] == 0 and r2["slots_skipped"] == 3 and r2["departments_created"] == 0
    assert client.post("/api/schedule-import/apply", json=body, headers=H(admin_token)).status_code == 400   # token used
    assert client.post(f"/api/schedule-import/preview?faculty_id={fid}", files=files,
                       headers=H(instructor_token)).status_code == 403
    assert client.post("/api/schedule-import/preview?faculty_id=9999", files=files, headers=H(admin_token)).status_code == 404
    bad = io.BytesIO(); wb = Workbook(); wb.active.append(["x"]); wb.save(bad)
    assert client.post(f"/api/schedule-import/preview?faculty_id={fid}",
                       files={"file": ("b.xlsx", bad.getvalue(), "application/octet-stream")},
                       headers=H(admin_token)).status_code == 400


def test_registrar_pdf_parses(client, admin_token, db_session):
    import os, pytest
    if not os.path.exists(PDF):
        pytest.skip("sample timetable PDF not available")
    rows = parser.parse_pdf(open(PDF, "rb").read())
    assert len(rows) > 100 and {"ELE", "Fresh", "MEC"} <= {r["program"] for r in rows}
    first = [r for r in rows if r["program"] == "Fresh" and r["group"] == "G1" and r["course_code"] == "PHY111"][0]
    assert (first["kind"], first["day_of_week"], first["start_time"], first["end_time"]) == ("lecture", 6, "09:00", "10:45")
    assert first["rooms"] == ["B11-1065"] and first["section_id"] == "3056" and isinstance(first["instructors"], list)


def test_delete_and_replace_an_upload(client, admin_token, db_session):
    c, doc, door, dept = _setup(db_session)
    fid = dept.faculty_id
    def up(rows):
        files = {"file": ("plan.xlsx", _xlsx(rows), "application/octet-stream")}
        j = client.post(f"/api/schedule-import/preview?faculty_id={fid}", files=files, headers=H(admin_token)).json()
        return client.post("/api/schedule-import/apply", json={"token": j["token"], "departments": {"ELE": dept.department_id}},
                           headers=H(admin_token), ).json()
    a = up([["ELE", 1, 1, "G1", "NEW101", "Intro", "Lecture", "Sun", "09:00", "10:45", "B99-1", "1", ""]])
    imports = client.get("/api/schedule-imports", headers=H(admin_token)).json()
    assert len(imports) == 1 and imports[0]["classes"] == 1 and imports[0]["filename"] == "plan.xlsx"
    # replace: the old classes go, the new file's come in
    files = {"file": ("plan2.xlsx", _xlsx([["ELE", 1, 1, "G1", "NEW101", "Intro", "Lab", "Mon", "11:00", "12:30", "B99-1", "2", ""]]),
                      "application/octet-stream")}
    j = client.post(f"/api/schedule-import/preview?faculty_id={fid}", files=files, headers=H(admin_token)).json()
    r = client.post("/api/schedule-import/apply", json={"token": j["token"], "departments": {"ELE": dept.department_id},
                                                         "replace_import_id": a["import_id"]}, headers=H(admin_token))
    assert r.status_code == 200 and r.json()["slots_created"] == 1
    kinds = [s.kind for s in db_session.query(models.CourseSlot).all()]
    assert kinds == ["lab"] and len(client.get("/api/schedule-imports", headers=H(admin_token)).json()) == 1
    # delete only the classes: the course/room stay
    new_id = r.json()["import_id"]
    d = client.post(f"/api/schedule-imports/{new_id}/remove", json=CRED, headers=H(admin_token)).json()
    assert d["slots_deleted"] == 1 and d["courses_deleted"] == 0
    assert db_session.query(models.Course).filter_by(code="NEW101").count() == 1
    # delete with created items: they were created by the FIRST upload, which is already gone -> upload a third time
    b = up([["ELE", 1, 1, "G1", "NEW202", "Other", "Lecture", "Sun", "09:00", "10:45", "B99-2", "3", ""]])
    d2 = client.post(f"/api/schedule-imports/{b['import_id']}/remove", json={**CRED, "remove_created": True}, headers=H(admin_token)).json()
    assert d2["courses_deleted"] == 1 and d2["rooms_deleted"] == 1
    assert db_session.query(models.Course).filter_by(code="NEW202").count() == 0
    assert db_session.query(models.Door).filter_by(code="B99-2").count() == 0
    assert client.post("/api/schedule-imports/9999/remove", json=CRED, headers=H(admin_token)).status_code == 404


def test_clear_semester_scopes(client, admin_token, db_session):
    import datetime
    from app import models
    h = {"Authorization": f"Bearer {admin_token}"}
    f = models.Faculty(name="Engineering"); db_session.add(f); db_session.flush()
    d = models.Department(name="CIV", faculty_id=f.faculty_id); db_session.add(d); db_session.flush()
    c1 = models.Course(code="CIV1", name="A", department_id=d.department_id, level="2", semester="3")
    c2 = models.Course(code="CIV2", name="B", department_id=d.department_id, level="2", semester="3")
    db_session.add_all([c1, c2]); db_session.flush()
    for c in (c1, c2):
        db_session.add(models.CourseSlot(course_id=c.course_id, kind="lecture", day_of_week=0,
                                         start_time=datetime.time(9), end_time=datetime.time(10), source="import"))
    u = models.User(name="S", email="s@x.edu", role="student", password_hash="x", faculty_id=f.faculty_id)
    db_session.add(u); db_session.flush()
    db_session.add(models.StudentEnrollment(student_id=u.user_id, course_id=c1.course_id, status="approved"))
    db_session.commit()
    body = {"faculty_id": f.faculty_id, "scope": "schedule", "email": ADMIN_EMAIL, "password": ADMIN_PW}
    assert client.post("/api/schedule/clear", json={**body, "password": "wrong-password"}, headers=h).status_code == 403
    r = client.post("/api/schedule/clear", json={**body, "password": "", "email": "", "dry_run": True}, headers=h).json()
    assert r["classes"] == 2 and db_session.query(models.CourseSlot).count() == 2
    assert client.post("/api/schedule/clear", json=body, headers=h).json()["classes"] == 2
    assert db_session.query(models.CourseSlot).count() == 0 and db_session.query(models.Course).count() == 2
    r = client.post("/api/schedule/clear", json={**body, "scope": "courses"}, headers=h).json()
    assert r["courses"] == 1 and r["kept"] == 1          # c1 has an approved registration
    assert [c.code for c in db_session.query(models.Course).all()] == ["CIV1"]
    r = client.post("/api/schedule/clear", json={**body, "scope": "enrollments"}, headers=h).json()
    assert r["registrations"] == 1 and db_session.query(models.StudentEnrollment).count() == 0


def test_pdf_lecturers_become_staff_with_windows(client, admin_token, db_session):
    """The registrar PDF's Arabic names are read, spelled in English, created as staff and given their classes."""
    import os, pytest
    if not os.path.exists(PDF):
        pytest.skip("sample timetable PDF not available")
    f = models.Faculty(name="Engineering Science"); db_session.add(f); db_session.flush()
    db_session.commit()
    files = {"file": ("t.pdf", open(PDF, "rb").read(), "application/pdf")}
    pv = client.post(f"/api/schedule-import/preview?faculty_id={f.faculty_id}", files=files, headers=H(admin_token)).json()
    names = {x["en"] for x in pv["lecturers"]}
    assert len(names) > 20 and all(x["en"] and x["ar"] for x in pv["lecturers"])
    assert all(any("a" <= ch.lower() <= "z" for ch in x["en"]) for x in pv["lecturers"])
    deps = {p["program"]: (p["department_id"] or p["new_name"]) for p in pv["programs"]}
    res = client.post("/api/schedule-import/apply", json={"token": pv["token"], "departments": deps}, headers=H(admin_token)).json()
    assert res["staff_created"] == len(pv["lecturers"]) and res["access_windows"] > 50
    assert all(len(a["password"]) >= 8 for a in res["staff_accounts"])
    staff = db_session.query(models.User).filter(models.User.role.in_(["doctor", "instructor"])).all()
    new = [u for u in staff if u.email in {a["email"] for a in res["staff_accounts"]}]
    assert len(new) == res["staff_created"] and all(u.must_change_password and u.department_id for u in new)
    assert res["course_assignments"] > 50 and db_session.query(models.CourseAssignment).count() == res["course_assignments"]
    slot = db_session.query(models.CourseSlot).filter(models.CourseSlot.lecturer_ids.isnot(None)).first()
    assert slot.instructor_label and slot.lecturer_ids
    # removing the upload removes the lecturers' access windows too
    imp_id = res["import_id"]
    assert client.post(f"/api/schedule-imports/{imp_id}/remove", json=CRED, headers=H(admin_token)).status_code == 200
    assert db_session.query(models.AccessWindow).filter_by(reason="Timetable").count() == 0
    assert db_session.query(models.CourseAssignment).count() == 0


def test_destructive_actions_need_the_admins_credentials(client, admin_token, db_session):
    h = H(admin_token)
    f = models.Faculty(name="Engineering"); db_session.add(f); db_session.commit()
    body = {"faculty_id": f.faculty_id, "scope": "schedule"}
    from app import security
    for bad in ({}, {"email": ADMIN_EMAIL, "password": "nope"}, {"email": "other@x.edu", "password": ADMIN_PW}):
        security._REAUTH_FAILS.clear()
        assert client.post("/api/schedule/clear", json={**body, **bad}, headers=h).status_code == 403
        assert client.post("/api/schedule-imports/1/remove", json=bad, headers=h).status_code == 403
        assert client.post("/api/users/bulk-delete", json={"role": "doctor", **bad}, headers=h).status_code == 403
    assert client.post("/api/schedule/clear", json={**body, **CRED}, headers=h).status_code == 200
    assert db_session.query(models.AuditLog).filter_by(action="reauth_failed").count() >= 3
    # repeated wrong guesses lock the confirmation for a while
    security._REAUTH_FAILS.clear()
    for _ in range(5):
        client.post("/api/schedule/clear", json={**body, "email": ADMIN_EMAIL, "password": "x"}, headers=h)
    assert client.post("/api/schedule/clear", json={**body, **CRED}, headers=h).status_code == 429
    security._REAUTH_FAILS.clear()


def test_shared_course_code_listed_under_every_department(client, admin_token, db_session):
    """MAT312 is in the ELE and MEC study plans: both departments must list it (own row each)."""
    import os, pytest
    if not os.path.exists(PDF):
        pytest.skip("sample timetable PDF not available")
    f = models.Faculty(name="Engineering Science"); db_session.add(f); db_session.commit()
    files = {"file": ("t.pdf", open(PDF, "rb").read(), "application/pdf")}
    pv = client.post(f"/api/schedule-import/preview?faculty_id={f.faculty_id}", files=files, headers=H(admin_token)).json()
    deps = {p["program"]: (p["department_id"] or p["new_name"]) for p in pv["programs"]}
    client.post("/api/schedule-import/apply", json={"token": pv["token"], "departments": deps, "create_staff": False},
                headers=H(admin_token))
    per_dept = {}
    for c in db_session.query(models.Course).filter(models.Course.level == "2").all():
        per_dept.setdefault(c.department_id, set()).add(c.code)
    assert len(per_dept) >= 6 and all(len(codes) >= 3 for codes in per_dept.values())
    shared = [code for code in set().union(*per_dept.values()) if sum(code in v for v in per_dept.values()) > 1]
    assert shared, "expected at least one course shared by several departments"


def test_duplicate_name_suggestions_and_merge():
    from app.services import schedule_import_service as imp
    people = [{"en": "Asmaa El-Sherif", "role": "doctor", "classes": 5}, {"en": "Asmaa Sherif", "role": "doctor", "classes": 2},
              {"en": "Tarek Negm", "role": "doctor", "classes": 3}, {"en": "Tarek Negm", "role": "instructor", "classes": 1}]
    d = imp.duplicate_suggestions(people[:3])
    assert d == [{"keep": "Asmaa El-Sherif", "merge": ["Asmaa Sherif"], "score": 1.0}]
    rows = [{"instructors": [{"en": "Asmaa Sherif", "ar": "", "title": "TA", "role": "instructor"}]},
            {"instructors": [{"en": "Asmaa El-Sherif", "ar": "", "title": "TA", "role": "instructor"}]}]
    canon, _ = imp._canon_names(rows, {"Asmaa Sherif": "Asmaa El-Sherif"})
    assert set(canon.values()) == {"Asmaa El-Sherif"}


def test_doctor_sees_own_weekly_classes(client, db_session):
    import datetime
    from app import security
    f = models.Faculty(name="E"); db_session.add(f); db_session.flush()
    d = models.Department(name="D", faculty_id=f.faculty_id); db_session.add(d); db_session.flush()
    c = models.Course(code="Q1", name="Q", department_id=d.department_id); db_session.add(c); db_session.flush()
    doc = models.User(name="Doc", email="dq@x.edu", role="doctor", password_hash=security.hash_password("pw123456"))
    other = models.User(name="Other", email="oq@x.edu", role="doctor", password_hash=security.hash_password("pw123456"))
    db_session.add_all([doc, other]); db_session.flush()
    db_session.add(models.CourseSlot(course_id=c.course_id, kind="lab", day_of_week=0, start_time=datetime.time(9), end_time=datetime.time(11),
                                     lecturer_ids=str(doc.user_id), source="import"))
    db_session.add(models.CourseSlot(course_id=c.course_id, kind="lecture", day_of_week=1, start_time=datetime.time(9), end_time=datetime.time(10),
                                     lecturer_ids=str(other.user_id), source="import"))
    db_session.commit()
    tok = client.post("/api/auth/login", json={"email": "dq@x.edu", "password": "pw123456"}).json()["access_token"]
    rows = client.get("/api/course-schedule/mine", headers=H(tok)).json()
    assert [(r["course_code"], r["kind"], r["day"]) for r in rows] == [("Q1", "lab", "Monday")]


def test_clear_courses_reports_why_a_course_is_kept_and_courses_all_removes_it(client, admin_token, db_session):
    """'Delete all courses' used to leave a course (e.g. Physics) behind without saying why."""
    c, doc, door, d = _setup(db_session)
    st = models.User(name="Stu", email="stu@x.edu", role="student", password_hash="x", study_year=3)
    db_session.add(st); db_session.flush()
    db_session.add(models.StudentEnrollment(student_id=st.user_id, course_id=c.course_id, status="approved"))
    sess = models.LectureSession(door_id=door.door_id, course_id=c.course_id, opener_id=doc.user_id,
                                 starts_at=__import__("datetime").datetime(2026, 1, 1, 9), ends_at=__import__("datetime").datetime(2026, 1, 1, 10))
    db_session.add(sess); db_session.commit()
    h = H(admin_token)
    body = {"faculty_id": d.faculty_id, "scope": "courses", **CRED}
    r = client.post("/api/schedule/clear", json=body, headers=h).json()
    assert r["kept"] >= 1 and r["kept_courses"][0]["code"] == "ECE301"
    assert any("registrations" in w for w in r["kept_courses"][0]["why"])      # tells the admin WHY
    r = client.post("/api/schedule/clear", json={**body, "scope": "courses_all", "dry_run": True, "password": ""}, headers=h).json()
    assert r["courses"] == 1 and r["registrations"] == 1 and r["lectures"] == 1 and r["kept_courses"] == []
    assert db_session.query(models.Course).count() == 1                         # dry run changed nothing
    r = client.post("/api/schedule/clear", json={**body, "scope": "courses_all"}, headers=h).json()
    assert r["courses"] == 1 and r["kept_courses"] == []
    db_session.expire_all()
    assert db_session.query(models.Course).count() == 0
    assert db_session.query(models.StudentEnrollment).count() == 0 and db_session.query(models.LectureSession).count() == 0


def test_course_usage_ignores_the_free_text_schedules_course_id():
    """PostgreSQL rejects `varchar = integer`; only integer columns may be compared with a course id (CI backend-postgres)."""
    from app.routers.course_schedule import _course_cols
    cols = {(c.table.name, c.name) for t in models.Base.metadata.sorted_tables for c in _course_cols(t)}
    assert ("schedules", "course_id") not in cols
    assert ("schedules", "course_ref_id") in cols and ("student_enrollments", "course_id") in cols
