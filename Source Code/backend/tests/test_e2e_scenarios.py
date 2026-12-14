"""End-to-end scenarios run through the real HTTP API with the SQLite test DB. They are AUTOMATED tests: the camera,
relay, PIR and sound sensors are simulated by calling the node endpoints directly. Nothing here proves a physical device."""
import datetime

import pytest

from app import models, security
from app.config import settings
from app.services import door_heartbeat, staleness_watchdog
from tests.test_cyber_physical import NODE, assign, enroll, mk_room, mk_user, token, verify

H = lambda t: {"Authorization": f"Bearer {t}"}


@pytest.fixture(autouse=True)
def _key(monkeypatch):
    monkeypatch.setattr(settings, "FACE_NODE_API_KEY", "node-secret")


def test_s1_authorized_doctor_enters_and_the_door_reports_open(client, db_session):
    door, _ = mk_room(db_session); doc = mk_user(db_session, "Doc1"); enroll(db_session, doc, 11); assign(db_session, door, doc)
    r = verify(client, door, 11)
    assert r["decision"] == "GRANT"
    # the decision alone never marks the door open; only the node's acknowledgment does
    assert db_session.get(models.Door, door.door_id).locked is True
    client.post("/api/face/node/ack", json={"door_code": door.code, "event_id": r["event_id"], "unlocked": True}, headers=NODE)
    db_session.expire_all()
    assert db_session.get(models.Door, door.door_id).locked is False
    client.post("/api/face/node/lock_state", json={"door_code": door.code, "locked": True}, headers=NODE)   # relay released
    db_session.expire_all()
    assert db_session.get(models.Door, door.door_id).locked is True


def test_s2_unauthorized_person_is_denied_and_logged(client, db_session):
    door, _ = mk_room(db_session); stranger = mk_user(db_session, "Stranger"); enroll(db_session, stranger, 12)
    before = db_session.query(models.AccessEvent).count()
    r = verify(client, door, 12)
    assert r["decision"] == "DENY"
    assert db_session.query(models.AccessEvent).count() == before + 1
    assert db_session.query(models.AccessEvent).order_by(models.AccessEvent.event_id.desc()).first().result == "denied"
    assert db_session.get(models.Door, door.door_id).locked is True


def test_s3_backend_failure_keeps_the_door_secure(client, db_session):
    door, _ = mk_room(db_session); doc = mk_user(db_session, "Doc3"); enroll(db_session, doc, 13); assign(db_session, door, doc)
    for body in ({"node_status": "camera_error"}, {"embedding": None}):
        r = client.post("/api/face/node/verify", json={"door_code": door.code, "quality": 0.9, "liveness_passed": True, **body}, headers=NODE).json()
        assert r["decision"] in ("UNAVAILABLE", "DENY")
    assert db_session.get(models.Door, door.door_id).locked is True
    # (the node side - "backend unreachable never opens" - is covered by face_node/tests, run separately)


def test_s4_admin_unlock_waits_for_physical_confirmation(client, db_session, admin_token):
    door, _ = mk_room(db_session)
    r = client.post(f"/api/doors/{door.door_id}/override", json={"action": "unlock"}, headers=H(admin_token)).json()
    assert r["pending"] is True and r["state"] == "locked"
    assert client.get(f"/api/doors/{door.door_id}", headers=H(admin_token)).json()["locked"] is True
    client.post("/api/face/node/lock_state", json={"door_code": door.code, "locked": False}, headers=NODE)
    body = client.get(f"/api/doors/{door.door_id}", headers=H(admin_token)).json()
    assert body["locked"] is False and body["pending_command"] is None and body["last_command_result"] == "confirmed"


def test_s5_student_face_belongs_to_one_account(db_session):
    a = mk_user(db_session, "Stu1", role="student"); b = mk_user(db_session, "Stu2", role="student")
    enroll(db_session, a, 21)
    with pytest.raises(ValueError, match="already registered"):
        enroll(db_session, b, 21)


def test_s7_timetabled_lecturer_enters_without_a_permanent_assignment(client, db_session, monkeypatch):
    from app.services import access_authorization_service as aas
    door, _ = mk_room(db_session); doc = mk_user(db_session, "Doc7"); enroll(db_session, doc, 31)
    now = datetime.datetime.utcnow()
    db_session.add(models.AccessWindow(door_id=door.door_id, user_id=doc.user_id, recurring=True, reason="Timetable",
                                       day_of_week=now.weekday(), start_time=datetime.time(0, 0), end_time=datetime.time(0, 1)))
    db_session.commit()
    monkeypatch.setattr(settings, "LECTURER_ROOM_FROM", "06:00"); monkeypatch.setattr(settings, "LECTURER_ROOM_TO", "23:00")
    monkeypatch.setattr(settings, "CAMPUS_TIMEZONE", "UTC")
    noon = now.replace(hour=12, minute=10, second=0, microsecond=0)
    assert aas.evaluate_door_authorization(db_session, doc, door, now=noon)["authorized"] is True          # late arrival, no let-in
    night = now.replace(hour=2, minute=0, second=0, microsecond=0)
    assert aas.evaluate_door_authorization(db_session, doc, door, now=night)["authorized"] is False       # outside campus hours
    stranger = mk_user(db_session, "NoTimetable")
    assert aas.evaluate_door_authorization(db_session, stranger, door, now=noon)["authorized"] is False


def test_s8_empty_room_reports_unoccupied_and_the_sensor_flag_flows_to_live_now(client, db_session, admin_token):
    door, _ = mk_room(db_session)
    client.post("/api/face/node/occupancy", json={"door_code": door.code, "occupied": True, "motion": True, "sound": False}, headers=NODE)
    live = client.get("/api/admin/live", headers=H(admin_token)).json()
    assert [r["occupied"] for r in live["rooms"] if r["code"] == door.code] == [True]
    client.post("/api/face/node/occupancy", json={"door_code": door.code, "occupied": False, "motion": False, "sound": False}, headers=NODE)
    live = client.get("/api/admin/live", headers=H(admin_token)).json()
    assert [r["occupied"] for r in live["rooms"] if r["code"] == door.code] == [False]


def test_s9_room_goes_offline_and_recovers(db_session):
    door, _ = mk_room(db_session)
    door.last_seen = datetime.datetime.utcnow() - datetime.timedelta(minutes=5); db_session.commit()
    assert door.code in staleness_watchdog.sweep_once(db_session)
    db_session.refresh(door)
    assert door.online is False
    assert db_session.query(models.Alert).filter_by(door_id=door.door_id, type="offline", resolved=False).count() == 1
    door_heartbeat.touch(db_session, door)
    db_session.refresh(door)
    assert door.online is True
    assert db_session.query(models.Alert).filter_by(door_id=door.door_id, type="offline", resolved=False).count() == 0


def test_s10_live_now_carries_freshness_and_pending_state(client, db_session, admin_token):
    door, _ = mk_room(db_session)
    client.post(f"/api/doors/{door.door_id}/override", json={"action": "unlock"}, headers=H(admin_token))
    live = client.get("/api/admin/live", headers=H(admin_token)).json()
    assert live["at"]                                           # the dashboard shows "Updated HH:MM:SS" / Stale from this
    row = [r for r in live["rooms"] if r["code"] == door.code][0]
    assert row["pending_command"] == "unlock" and row["locked"] is True
