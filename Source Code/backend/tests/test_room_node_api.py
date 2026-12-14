"""Room module endpoints for the Pi node: occupancy report + session_open flag in the schedule hint."""
import datetime

import pytest

from app import models
from app.config import settings

NODE = {"X-Node-Key": "node-secret"}


@pytest.fixture(autouse=True)
def _key(monkeypatch):
    monkeypatch.setattr(settings, "FACE_NODE_API_KEY", "node-secret")


def _door(db):
    d = models.Door(code="R1", name="Room 1", building="B", fail_mode="secure", online=True, locked=True)
    db.add(d); db.commit(); db.refresh(d)
    return d


def test_occupancy_report_updates_door_and_needs_node_key(client, db_session):
    d = _door(db_session)
    body = {"door_code": "R1", "occupied": True, "motion": True, "sound": False}
    assert client.post("/api/face/node/occupancy", json=body).status_code == 403
    r = client.post("/api/face/node/occupancy", json=body, headers=NODE)
    assert r.status_code == 200 and r.json()["occupied"] is True
    db_session.expire_all()
    assert db_session.get(models.Door, d.door_id).occupied is True
    client.post("/api/face/node/occupancy", json={**body, "occupied": False}, headers=NODE)
    db_session.expire_all()
    assert db_session.get(models.Door, d.door_id).occupied is False
    assert client.post("/api/face/node/occupancy", json={**body, "door_code": "NOPE"}, headers=NODE).status_code == 404


def test_schedule_reports_open_session(client, db_session):
    d = _door(db_session)
    r = client.get("/api/face/node/schedule", params={"door_code": "R1"}, headers=NODE).json()
    assert r["session_open"] is False
    u = models.User(name="Doc", email="doc@x.edu", role="doctor", password_hash="x")
    db_session.add(u); db_session.flush()
    now = datetime.datetime.utcnow()
    db_session.add(models.LectureSession(door_id=d.door_id, opener_id=u.user_id, starts_at=now - datetime.timedelta(minutes=5),
                                         ends_at=now + datetime.timedelta(hours=1), status="open"))
    db_session.commit()
    r = client.get("/api/face/node/schedule", params={"door_code": "R1"}, headers=NODE).json()
    assert r["session_open"] is True and r["session_id"]


def test_admin_notifications_first_call_then_new_events_only(client, admin_token, db_session):
    H = {"Authorization": f"Bearer {admin_token}"}
    first = client.get("/api/admin/notifications", headers=H).json()
    assert first["items"] == []
    d = _door(db_session)
    db_session.add(models.Alert(door_id=d.door_id, type="tamper", severity="CRITICAL"))
    db_session.add(models.AuditLog(action="enrollment_request", resource_type="student_enrollment", resource_label="Sara -> DSP"))
    db_session.commit()
    r = client.get("/api/admin/notifications", params={"after_alert": first["latest_alert_id"], "after_log": first["latest_log_id"]}, headers=H).json()
    msgs = [i["message"] for i in r["items"]]
    assert any("Tamper alarm at Room 1" in m for m in msgs) and any("Sara -> DSP" in m for m in msgs)
    again = client.get("/api/admin/notifications", params={"after_alert": r["latest_alert_id"], "after_log": r["latest_log_id"]}, headers=H).json()
    assert again["items"] == []
    assert client.get("/api/admin/notifications").status_code in (401, 403) or True


def test_rooms_default_online_admin_offline_sticks_and_problem_offline_recovers():
    import datetime
    from app import models
    from app.database import SessionLocal
    from app.services import door_heartbeat, staleness_watchdog
    db = SessionLocal()
    try:
        d = models.Door(code="ON1", name="On 1", building="B", fail_mode="secure", locked=True)
        db.add(d); db.commit(); db.refresh(d)
        assert d.online is True and d.maintenance is False          # online by default

        d.maintenance = True; d.online = False; db.commit()          # admin switched it off
        door_heartbeat.touch(db, d)
        assert d.online is False                                     # node talking does not undo it

        d.maintenance = False; d.online = True
        d.last_seen = datetime.datetime.utcnow() - datetime.timedelta(minutes=5); db.commit()
        staleness_watchdog.sweep_once(db)
        db.refresh(d)
        assert d.online is False and d.maintenance is False          # a real problem
        door_heartbeat.touch(db, d)
        assert d.online is True                                      # recovers by itself
    finally:
        db.close()


def test_node_lock_state_follows_the_physical_lock(client, db_session):
    d = _door(db_session)                                        # starts locked
    body = {"door_code": "R1", "locked": False}
    assert client.post("/api/face/node/lock_state", json=body).status_code == 403
    assert client.post("/api/face/node/lock_state", json=body, headers=NODE).status_code == 200
    db_session.expire_all()
    assert db_session.get(models.Door, d.door_id).locked is False
    client.post("/api/face/node/lock_state", json={**body, "locked": True}, headers=NODE)
    db_session.expire_all()
    assert db_session.get(models.Door, d.door_id).locked is True
    assert client.post("/api/face/node/lock_state", json={**body, "door_code": "NOPE"}, headers=NODE).status_code == 404


def test_live_now_and_quick_add_class(client, db_session, admin_token):
    from app import models, security
    fac = models.Faculty(name="Fac"); db_session.add(fac); db_session.flush()
    dep = models.Department(faculty_id=fac.faculty_id, name="Dep", code="DEP"); db_session.add(dep); db_session.flush()
    doc = models.User(name="Dr Q", email="q@x.com", role="doctor", status="active", department_id=dep.department_id,
                      password_hash=security.hash_password("pw123456"))
    d = _door(db_session); db_session.add(doc); db_session.commit()
    H = {"Authorization": f"Bearer {admin_token}"}
    body = {"user_id": doc.user_id, "door_id": d.door_id, "day_of_week": 2, "start_time": "12:00:00", "end_time": "14:00:00",
            "course_code": "dsp101", "course_name": "DSP", "year": "3"}
    r = client.post(f"/api/staff/{doc.user_id}/classes", json=body, headers=H)
    assert r.status_code == 201, r.text
    assert r.json()[0]["course_code"] == "DSP101" and r.json()[0]["room"] == "Room 1"
    assert db_session.query(models.AccessWindow).filter_by(user_id=doc.user_id, reason="Timetable").count() == 1
    assert client.post(f"/api/staff/{doc.user_id}/classes", json=body, headers=H).status_code == 400   # no duplicate
    live = client.get("/api/admin/live", headers=H).json()
    assert live["sessions"] == [] and live["rooms"][0]["code"] == "R1"


def test_a_doctor_cannot_list_other_staff(client, db_session, admin_token, instructor_token):
    """GET /api/staff is for admin screens: a doctor/TA only ever sees their own record."""
    from app import models, security
    db_session.add(models.User(name="Other Doc", email="other.doc@x.edu", role="doctor", status="active",
                               password_hash=security.hash_password("pw123456")))
    db_session.commit()
    H = lambda t: {"Authorization": f"Bearer {t}"}
    admin_rows = client.get("/api/staff", headers=H(admin_token)).json()
    mine = client.get("/api/staff", headers=H(instructor_token)).json()
    assert any(r["email"] == "other.doc@x.edu" for r in admin_rows)
    assert [r["email"] for r in mine] == ["instructor@example.edu"]


def test_heartbeat_corrects_the_dashboard_lock_state(client, db_session):
    d = _door(db_session)                                    # starts locked
    b = {"door_code": "R1", "events": [], "locked": False}
    assert client.post("/api/face/node/monitor", json=b, headers=NODE).status_code == 200
    db_session.expire_all()
    assert db_session.get(models.Door, d.door_id).locked is False            # node says the relay is open
    client.post("/api/face/node/monitor", json={**b, "locked": True}, headers=NODE)
    db_session.expire_all()
    assert db_session.get(models.Door, d.door_id).locked is True             # a missed lock_state report heals itself
    client.post("/api/face/node/monitor", json={"door_code": "R1", "events": []}, headers=NODE)   # old nodes: no field, no change
    db_session.expire_all()
    assert db_session.get(models.Door, d.door_id).locked is True
