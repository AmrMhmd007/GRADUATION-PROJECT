"""Admin weekly timetable per Doctor/TA: bulk save -> recurring access windows, campus time zone."""
import datetime

from app import models, security
from app.services import access_authorization_service as aas


def _h(tok):
    return {"Authorization": f"Bearer {tok}"}


def _door(db, code):
    d = models.Door(code=code, name=f"Room {code}", building="B", fail_mode="secure", online=True, locked=True)
    db.add(d); db.commit(); db.refresh(d)
    return d


def _staff(db, name="Doc Tim", role="doctor"):
    u = models.User(name=name, email=f"{name.lower().replace(' ', '.')}@example.edu", role=role,
                    password_hash=security.hash_password("pw123456"))
    db.add(u); db.commit(); db.refresh(u)
    return u


def _row(door, day=0, s="09:00", e="11:00", **kw):
    return {"door_id": door.door_id, "day_of_week": day, "start_time": s, "end_time": e, **kw}


def test_save_creates_all_doors_and_get_returns_them(client, admin_token, db_session):
    a, b, u = _door(db_session, "T1"), _door(db_session, "T2"), None
    u = _staff(db_session)
    r = client.put(f"/api/staff/{u.user_id}/timetable", headers=_h(admin_token),
                   json={"entries": [_row(a, 0), _row(a, 2, "10:00", "12:30"), _row(b, 0, "13:00", "15:00")]})
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["entries"]) == 3 and body["timezone"]
    assert {e["door_code"] for e in body["entries"]} == {"T1", "T2"}
    assert client.get(f"/api/staff/{u.user_id}/timetable", headers=_h(admin_token)).json()["entries"] == body["entries"]
    # no permanent assignment is created
    assert db_session.query(models.DoorAssignment).count() == 0


def test_save_replaces_only_timetable_rows(client, admin_token, db_session):
    a = _door(db_session, "T3"); u = _staff(db_session)
    manual = models.AccessWindow(door_id=a.door_id, user_id=u.user_id, recurring=True, day_of_week=4,
                                 start_time=datetime.time(8), end_time=datetime.time(9), reason="manual")
    db_session.add(manual); db_session.commit()
    url = f"/api/staff/{u.user_id}/timetable"
    client.put(url, headers=_h(admin_token), json={"entries": [_row(a, 0), _row(a, 1)]})
    r = client.put(url, headers=_h(admin_token), json={"entries": [_row(a, 3)]})
    assert [e["day_of_week"] for e in r.json()["entries"]] == [3]
    db_session.expire_all()
    assert db_session.get(models.AccessWindow, manual.access_window_id) is not None
    client.put(url, headers=_h(admin_token), json={"entries": []})
    assert client.get(url, headers=_h(admin_token)).json()["entries"] == []


def test_invalid_row_writes_nothing(client, admin_token, db_session):
    a = _door(db_session, "T4"); u = _staff(db_session)
    url = f"/api/staff/{u.user_id}/timetable"
    client.put(url, headers=_h(admin_token), json={"entries": [_row(a, 0)]})
    for bad in ([_row(a, 1), _row(a, 2, "12:00", "10:00")],
                [_row(a, 1), {**_row(a, 2), "door_id": 99999}],
                [_row(a, 1), _row(a, 1)],
                [_row(a, 1, course_id=99999)]):
        assert client.put(url, headers=_h(admin_token), json={"entries": bad}).status_code in (400, 404)
    assert client.put(url, headers=_h(admin_token), json={"entries": [_row(a, 7)]}).status_code == 422
    got = client.get(url, headers=_h(admin_token)).json()["entries"]
    assert [e["day_of_week"] for e in got] == [0]


def test_only_staff_and_only_admin(client, admin_token, instructor_token, db_session):
    a = _door(db_session, "T5")
    student = _staff(db_session, "Other Admin", role="admin")
    assert client.put(f"/api/staff/{student.user_id}/timetable", headers=_h(admin_token), json={"entries": []}).status_code == 400
    u = _staff(db_session)
    assert client.put(f"/api/staff/{u.user_id}/timetable", headers=_h(instructor_token), json={"entries": [_row(a)]}).status_code in (401, 403)
    assert client.get(f"/api/staff/{u.user_id}/timetable").status_code in (401, 403)
    assert client.get("/api/staff/99999/timetable", headers=_h(admin_token)).status_code == 404


def test_timetable_grants_access_only_in_campus_time(client, admin_token, db_session, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "CAMPUS_TIMEZONE", "Africa/Cairo")
    # This test is about the window itself and the time zone. The broader "lecturer in the room's timetable may enter
    # during campus hours" rule has its own test (test_cyber_physical), so it is switched off here.
    monkeypatch.setattr(settings, "LECTURER_ROOM_FROM", "00:00")
    monkeypatch.setattr(settings, "LECTURER_ROOM_TO", "00:00")
    a = _door(db_session, "T6"); u = _staff(db_session)
    client.put(f"/api/staff/{u.user_id}/timetable", headers=_h(admin_token),
               json={"entries": [_row(a, 3, "10:00", "12:00")]})   # Thursday 10-12 Cairo
    # 2026-12-03 is a Thursday; Cairo is UTC+2 in winter -> 10:30 Cairo = 08:30 UTC
    inside = datetime.datetime(2026, 12, 3, 8, 30)
    outside_utc_reading = datetime.datetime(2026, 12, 3, 10, 30)  # 12:30 Cairo -> closed
    assert aas.evaluate_door_authorization(db_session, u, a, now=inside)["authorized"] is True
    assert aas.evaluate_door_authorization(db_session, u, a, now=outside_utc_reading)["authorized"] is False


def test_campus_local_handles_dst(monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "CAMPUS_TIMEZONE", "Europe/Berlin")
    assert aas.campus_local(datetime.datetime(2026, 1, 15, 12, 0)).hour == 13
    assert aas.campus_local(datetime.datetime(2026, 7, 15, 12, 0)).hour == 14


def test_staff_sees_timetable_rooms_and_todays_classes(client, admin_token, db_session, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "CAMPUS_TIMEZONE", "UTC")
    a = _door(db_session, "T7"); _door(db_session, "T8")
    u = _staff(db_session, "Doc Vis")
    client.put(f"/api/staff/{u.user_id}/timetable", headers=_h(admin_token), json={"entries": [_row(a, datetime.datetime.utcnow().weekday())]})
    tok = client.post("/api/auth/login", json={"email": u.email, "password": "pw123456"}).json()["access_token"]
    doors = client.get("/api/doors", headers=_h(tok)).json()
    assert [d["code"] for d in doors] == ["T7"]
    assert client.get(f"/api/doors/{a.door_id}", headers=_h(tok)).status_code == 200
    classes = client.get("/api/occupancy/my-classes", headers=_h(tok)).json()
    assert [c["door_code"] for c in classes] == ["T7"]


def test_permanent_assignment_is_reported_and_always_opens(client, admin_token, db_session):
    a = _door(db_session, "T9"); u = _staff(db_session, "Doc Perm")
    db_session.add(models.DoorAssignment(door_id=a.door_id, instructor_id=u.user_id)); db_session.commit()
    r = client.put(f"/api/staff/{u.user_id}/timetable", headers=_h(admin_token), json={"entries": [_row(a, 3, "10:00", "11:00")]})
    assert [p["door_code"] for p in r.json()["permanent_access"]] == ["T9"]
    off_hours = datetime.datetime(2026, 12, 6, 3, 0)   # a Sunday 03:00: outside the slot
    assert aas.evaluate_door_authorization(db_session, u, a, now=off_hours)["authorized"] is True


def test_system_settings_report_campus_timezone(client, admin_token):
    r = client.get("/api/system/settings", headers=_h(admin_token)).json()
    assert r["campus_timezone"] and "checkout_time" in r


def test_request_button_tells_staff_to_use_the_camera_when_their_slot_is_active(client, admin_token, db_session, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "CAMPUS_TIMEZONE", "UTC")
    a = _door(db_session, "T10"); u = _staff(db_session, "Doc Now")
    now = datetime.datetime.utcnow()
    db_session.add(models.AccessWindow(door_id=a.door_id, user_id=u.user_id, recurring=True, day_of_week=now.weekday(),
                                       start_time=datetime.time(0, 0), end_time=datetime.time(23, 59, 59)))
    db_session.commit()
    tok = client.post("/api/auth/login", json={"email": u.email, "password": "pw123456"}).json()["access_token"]
    r = client.post(f"/api/doors/{a.door_id}/request-access", headers=_h(tok))
    assert r.status_code == 409 and "camera" in r.json()["detail"]
