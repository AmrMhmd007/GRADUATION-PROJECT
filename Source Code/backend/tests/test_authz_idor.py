"""Authorization (not just authentication): a logged-in user may only reach their own / their rooms' data.
Identities: admin, doctor A (owns room RA + course CA), doctor B (owns room RB + course CB), a TA, student A, student B."""
import datetime

import pytest

from app import models, security

NOW = datetime.datetime.utcnow()


@pytest.fixture
def world(db_session):
    db = db_session
    mk = lambda n, e, role: models.User(name=n, email=e, role=role, status="active", password_hash=security.hash_password("pw123456"))
    docA, docB, ta = mk("Doc A", "doca@x.edu", "doctor"), mk("Doc B", "docb@x.edu", "doctor"), mk("TA One", "ta1@x.edu", "instructor")
    stA, stB = mk("Stu A", "stua@x.edu", "student"), mk("Stu B", "stub@x.edu", "student")
    db.add_all([docA, docB, ta, stA, stB]); db.flush()
    fac = models.Faculty(name="Fac"); db.add(fac); db.flush()
    dep = models.Department(faculty_id=fac.faculty_id, name="Dep", code="DP"); db.add(dep); db.flush()
    cA = models.Course(department_id=dep.department_id, code="CA1", name="Course A")
    cB = models.Course(department_id=dep.department_id, code="CB1", name="Course B")
    rA = models.Door(code="RA", name="Room A", building="B1", fail_mode="secure", online=True, locked=True)
    rB = models.Door(code="RB", name="Room B", building="B1", fail_mode="secure", online=True, locked=True)
    db.add_all([cA, cB, rA, rB]); db.flush()
    db.add_all([models.DoorAssignment(door_id=rA.door_id, instructor_id=docA.user_id),
                models.DoorAssignment(door_id=rB.door_id, instructor_id=docB.user_id),
                models.CourseAssignment(course_id=cA.course_id, user_id=docA.user_id),
                models.CourseAssignment(course_id=cB.course_id, user_id=docB.user_id)])
    zA = models.Zone(name="Zone A", door_id=rA.door_id); zB = models.Zone(name="Zone B", door_id=rB.door_id)
    db.add_all([zA, zB]); db.flush()
    db.add_all([models.Sensor(zone_id=zA.zone_id, sensor_type="PIR", status="online"),
                models.Sensor(zone_id=zB.zone_id, sensor_type="PIR", status="online"),
                models.Device(zone_id=zA.zone_id, name="Lamp A", type="LIGHT"),
                models.Device(zone_id=zB.zone_id, name="Lamp B", type="LIGHT")])
    sA = models.LectureSession(door_id=rA.door_id, opener_id=docA.user_id, course_id=cA.course_id, starts_at=NOW, ends_at=NOW + datetime.timedelta(hours=1), status="open")
    sB = models.LectureSession(door_id=rB.door_id, opener_id=docB.user_id, course_id=cB.course_id, starts_at=NOW, ends_at=NOW + datetime.timedelta(hours=1), status="open")
    db.add_all([sA, sB]); db.flush()
    db.add_all([models.Alert(door_id=rA.door_id, type="forced_entry", severity="CRITICAL"),
                models.Alert(door_id=rB.door_id, type="forced_entry", severity="CRITICAL")])
    treqB = models.TimetableRequest(user_id=docB.user_id, status="pending", entries_json="[]"); db.add(treqB)
    db.commit()
    tok = lambda u: {"Authorization": "Bearer " + security.create_access_token(u.email, u.role)}
    return dict(docA=tok(docA), docB=tok(docB), ta=tok(ta), stA=tok(stA), stB=tok(stB), rA=rA, rB=rB, zA=zA, zB=zB, sA=sA, sB=sB,
                cA=cA, cB=cB, treqB=treqB, docA_u=docA, docB_u=docB, db=db)


def test_alerts_are_scoped_to_the_staff_members_own_rooms(client, world, admin_token):
    mine = client.get("/api/alerts", headers=world["docA"]).json()
    assert [a["door_id"] for a in mine] == [world["rA"].door_id]
    assert client.get("/api/alerts", headers=world["ta"]).json() == []
    assert len(client.get("/api/alerts", headers={"Authorization": f"Bearer {admin_token}"}).json()) == 2


def test_room_power_history_needs_the_room(client, world):
    assert client.get(f"/api/doors/{world['rA'].door_id}/power", headers=world["docA"]).status_code == 200
    assert client.get(f"/api/doors/{world['rB'].door_id}/power", headers=world["docA"]).status_code == 403


def test_zones_sensors_devices_only_for_own_rooms(client, world):
    zs = client.get("/api/zones", headers=world["docA"]).json()
    assert [z["name"] for z in zs] == ["Zone A"]
    assert client.get(f"/api/zones/{world['zB'].zone_id}", headers=world["docA"]).status_code == 404
    assert client.get(f"/api/zones/{world['zB'].zone_id}/sensors", headers=world["docA"]).status_code == 404
    assert client.get(f"/api/zones/{world['zB'].zone_id}/devices", headers=world["docA"]).status_code == 404
    assert client.get(f"/api/zones/{world['zA'].zone_id}/devices", headers=world["docA"]).status_code == 200
    assert {s["zone_id"] for s in client.get("/api/sensors", headers=world["docA"]).json()} == {world["zA"].zone_id}
    assert client.get("/api/zones", headers=world["ta"]).json() == []


@pytest.mark.parametrize("url", ["/api/energy/current", "/api/energy/savings-estimate", "/api/energy/timeseries?granularity=daily",
                                 "/api/automation/summary", "/api/automation/logs", "/api/hardware-health"])
def test_campus_wide_telemetry_is_admin_only(client, world, admin_token, url):
    assert client.get(url, headers=world["docA"]).status_code == 403
    assert client.get(url, headers=world["ta"]).status_code == 403
    assert client.get(url, headers=world["stA"]).status_code == 403
    assert client.get(url, headers={"Authorization": f"Bearer {admin_token}"}).status_code == 200


def test_search_alerts_are_scoped_to_the_staff_members_rooms(client, world):
    rows = client.get("/api/search?q=forced", headers=world["docA"]).json()["results"]
    assert [r["id"] for r in rows if r["type"] == "alert"] and all("Room B" not in r["title"] for r in rows)


def test_attendance_sessions_are_private_to_their_lecturer(client, world):
    sA, sB = world["sA"].session_id, world["sB"].session_id
    assert client.get(f"/api/attendance/sessions/{sA}", headers=world["docA"]).status_code == 200
    assert client.get(f"/api/attendance/sessions/{sB}", headers=world["docA"]).status_code == 404
    assert client.get(f"/api/attendance/sessions/{sA}", headers=world["ta"]).status_code == 404
    assert [s["session_id"] for s in client.get("/api/attendance/live", headers=world["docA"]).json()] == [sA]
    body = {"status": "present", "reason": "seen on camera"}
    assert client.put(f"/api/attendance/sessions/{sB}/students/1",
                      json=body, headers=world["docA"]).status_code == 404
    assert client.get(f"/api/attendance/course/{world['cB'].course_id}/export", headers=world["docA"]).status_code == 404


def test_attendance_report_download_is_private(client, world):
    db = world["db"]
    r = models.AttendanceReport(session_id=world["sB"].session_id, opener_id=world["docB_u"].user_id, course_id=world["cB"].course_id,
                                file_path="nope.xlsx", present_count=0, late_count=0, absent_count=0)
    db.add(r); db.commit()
    assert client.get(f"/api/attendance/reports/{r.report_id}/download", headers=world["docA"]).status_code == 404
    assert [x["report_id"] for x in client.get("/api/attendance/reports", headers=world["docA"]).json()] == []


def test_a_request_can_only_be_cancelled_by_its_owner(client, world):
    rid = world["treqB"].request_id
    assert client.delete(f"/api/timetable-requests/{rid}", headers=world["docA"]).status_code == 404
    assert client.delete(f"/api/timetable-requests/{rid}", headers=world["stA"]).status_code == 403
    assert client.delete(f"/api/timetable-requests/{rid}", headers=world["docB"]).status_code == 204


def test_room_controls_need_assignment(client, world):
    rB = world["rB"].door_id
    for path in ("ac", "light"):
        assert client.post(f"/api/doors/{rB}/{path}", json={"on": True}, headers=world["docA"]).status_code in (400, 403)
    assert client.post(f"/api/doors/{rB}/override", json={"action": "unlock"}, headers=world["docB"]).status_code == 403
    assert client.get(f"/api/doors/{rB}", headers=world["docA"]).status_code == 403
    assert client.get(f"/api/doors/{rB}/logs", headers=world["docA"]).status_code == 403
    assert [d["code"] for d in client.get("/api/doors", headers=world["docA"]).json()] == ["RA"]


def test_cannot_check_or_read_another_users_authorization(client, world):
    rA = world["rA"].door_id
    other = world["docB_u"].user_id
    assert client.get(f"/api/doors/{rA}/authorization?user_id={other}", headers=world["docA"]).status_code == 403
    assert client.get(f"/api/access-windows?user_id={other}", headers=world["docA"]).json() == []


def test_students_cannot_reach_staff_or_admin_apis(client, world):
    for url in ("/api/doors", "/api/staff", "/api/alerts", "/api/zones", "/api/access-events", "/api/attendance/live",
                "/api/courses", "/api/faculties", "/api/search?q=abc", "/api/users", "/api/audit-logs"):
        assert client.get(url, headers=world["stA"]).status_code in (403, 404), url


def test_unauthenticated_requests_are_refused(client, world):
    for url in ("/api/doors", "/api/alerts", "/api/zones", "/api/staff", "/api/users/me"):
        assert client.get(url).status_code in (401, 403), url


def test_deactivated_accounts_lose_login_tokens_and_door_access(client, world):
    from app.services import access_authorization_service as aas
    db, doc = world["db"], world["docA_u"]
    assert client.get("/api/doors", headers=world["docA"]).status_code == 200
    assert aas.evaluate_door_authorization(db, doc, world["rA"])["authorized"] is True
    doc.status = "inactive"; db.commit()
    assert client.get("/api/doors", headers=world["docA"]).status_code == 401           # an old token stops working
    assert client.post("/api/auth/refresh", headers=world["docA"]).status_code == 401
    assert client.post("/api/auth/login", json={"email": "doca@x.edu", "password": "pw123456"}).status_code == 403
    ev = aas.evaluate_door_authorization(db, doc, world["rA"])
    assert ev["authorized"] is False and "deactivated" in ev["reason"]
