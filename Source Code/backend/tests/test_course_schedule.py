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
    assert r.json() == {"departments_created": 1, "courses_created": 2, "rooms_created": 3, "slots_created": 3,
                        "slots_skipped": 0}
    assert db_session.query(models.Door).filter_by(code="B11-1065").first().name == "Lab B11-1065"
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
    assert first["rooms"] == ["B11-1065"] and first["section_id"] == "3056" and first["instructors"] == []
