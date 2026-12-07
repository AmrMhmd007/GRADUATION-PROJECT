"""Course schedule: manual slots, Excel/PDF import preview + apply."""
import io

from openpyxl import Workbook

from app import models, security
from app.services import schedule_parser as parser

H = lambda t: {"Authorization": f"Bearer {t}"}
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
    t = client.get("/api/course-schedule/template", headers=H(admin_token))
    assert t.status_code == 200 and t.content[:2] == b"PK"
    data = _xlsx([["ELE", 3, 2, "G1", "ECE301", "DSP", "Lecture", "Sunday", "09:00", "10:45", door.code, "3056", "dr@x.edu"],
                  ["ELE", 3, 2, "G1", "ECE302", "Circuits", "Lab", "Tue", "11:00", "12:30", "B11-1065 | B11-1066", "3057", ""],
                  ["ELE", 3, 2, "G1", "ECE301", "DSP", "Funday", "Monday", "10:00", "09:00", door.code, "", ""]])
    files = {"file": ("s.xlsx", data, "application/octet-stream")}
    pv = client.post("/api/schedule-import/preview", files=files, headers=H(admin_token))
    assert pv.status_code == 200, pv.text
    j = pv.json()
    assert j["rows"] == 2 and len(j["errors"]) == 1 and j["programs"][0]["suggested_department_id"] == dept.department_id
    assert any(i["suggested_user_id"] == doc.user_id for i in j["instructors"])
    body = {"token": j["token"], "departments": {"ELE": dept.department_id}, "lecturers": {"dr@x.edu": doc.user_id}}
    r = client.post("/api/schedule-import/apply", json=body, headers=H(admin_token))
    assert r.status_code == 200 and r.json()["slots_created"] == 2 and r.json()["courses_created"] == 1
    assert r.json()["rooms_created"] == 2 and r.json()["windows_created"] == 1
    again = client.post("/api/schedule-import/preview", files=files, headers=H(admin_token)).json()
    r2 = client.post("/api/schedule-import/apply", json={**body, "token": again["token"]}, headers=H(admin_token)).json()
    assert r2["slots_created"] == 0 and r2["slots_skipped"] == 2
    assert client.post("/api/schedule-import/apply", json=body, headers=H(admin_token)).status_code == 400   # token used
    assert client.post("/api/schedule-import/preview", files=files, headers=H(instructor_token)).status_code == 403
    bad = io.BytesIO(); wb = Workbook(); wb.active.append(["x"]); wb.save(bad)
    assert client.post("/api/schedule-import/preview", files={"file": ("b.xlsx", bad.getvalue(), "application/octet-stream")},
                       headers=H(admin_token)).status_code == 400


def test_registrar_pdf_parses(client, admin_token, db_session):
    import os, pytest
    if not os.path.exists(PDF):
        pytest.skip("sample timetable PDF not available")
    rows = parser.parse_pdf(open(PDF, "rb").read())
    assert len(rows) > 100 and {"ELE", "Fresh", "MEC"} <= {r["program"] for r in rows}
    first = [r for r in rows if r["program"] == "Fresh" and r["group"] == "G1" and r["course_code"] == "PHY111"][0]
    assert (first["kind"], first["day_of_week"], first["start_time"], first["end_time"]) == ("lecture", 6, "09:00", "10:45")
    assert first["rooms"] == ["B11-1065"] and first["section_id"] == "3056"
