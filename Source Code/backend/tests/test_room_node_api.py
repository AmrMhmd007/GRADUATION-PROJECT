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
