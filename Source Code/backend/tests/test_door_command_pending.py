"""Admin Lock/Unlock is a pending command: door.locked is the PHYSICAL state and only a node report changes it.
Nothing here touches a relay: the node's reports are simulated through the HTTP endpoints."""
import datetime

import pytest

from app import models
from app.config import settings
from app.services import door_command_service as dcs

NODE = {"X-Node-Key": "node-secret"}


@pytest.fixture(autouse=True)
def _key(monkeypatch):
    monkeypatch.setattr(settings, "FACE_NODE_API_KEY", "node-secret")


@pytest.fixture
def door(db_session):
    d = models.Door(code="P1", name="Room P1", building="B", fail_mode="secure", online=True, locked=True)
    db_session.add(d); db_session.commit(); db_session.refresh(d)
    return d


def H(t):
    return {"Authorization": f"Bearer {t}"}


def _fresh(db, door):
    db.expire_all()
    return db.get(models.Door, door.door_id)


def _override(client, tok, door, action):
    return client.post(f"/api/doors/{door.door_id}/override", json={"action": action}, headers=H(tok))


def _report(client, locked, **kw):
    return client.post("/api/face/node/lock_state", json={"door_code": "P1", "locked": locked, **kw}, headers=NODE)


def test_unlock_stays_pending_until_the_node_confirms(client, db_session, admin_token, door):
    r = _override(client, admin_token, door, "unlock")
    assert r.status_code == 200 and r.json()["pending"] is True and r.json()["state"] == "locked"
    d = _fresh(db_session, door)
    assert d.locked is True and d.pending_command == "unlock"
    out = _report(client, False).json()
    assert out["outcome"] == "confirmed"
    d = _fresh(db_session, door)
    assert d.locked is False and d.pending_command is None and d.last_command_result == "confirmed"


def test_lock_command_confirmed_by_heartbeat(client, db_session, admin_token, door):
    door.locked = False; db_session.commit()
    _override(client, admin_token, door, "lock")
    assert _fresh(db_session, door).locked is False                       # still physically open
    client.post("/api/face/node/monitor", json={"door_code": "P1", "events": [], "locked": True}, headers=NODE)
    d = _fresh(db_session, door)
    assert d.locked is True and d.pending_command is None and d.last_command_result == "confirmed"


def test_heartbeat_with_old_state_does_not_confirm(client, db_session, admin_token, door):
    _override(client, admin_token, door, "unlock")
    client.post("/api/face/node/monitor", json={"door_code": "P1", "events": [], "locked": True}, headers=NODE)
    d = _fresh(db_session, door)
    assert d.locked is True and d.pending_command == "unlock"             # relay hasn't moved yet: still pending


def test_timeout_reports_not_confirmed_and_keeps_state(client, db_session, admin_token, door):
    _override(client, admin_token, door, "unlock")
    d = _fresh(db_session, door)
    d.pending_since = datetime.datetime.utcnow() - datetime.timedelta(seconds=settings.DOOR_COMMAND_TIMEOUT_SECONDS + 5)
    db_session.commit()
    body = client.get(f"/api/doors/{door.door_id}", headers=H(admin_token)).json()
    assert body["locked"] is True and body["pending_command"] is None and body["last_command_result"] == "timeout"


def test_timeout_with_node_offline_is_labelled(client, db_session, admin_token, door):
    door.online = False; db_session.commit()
    r = _override(client, admin_token, door, "unlock").json()
    assert r["node_online"] is False and r["pending"] is True
    d = _fresh(db_session, door)
    d.pending_since = datetime.datetime.utcnow() - datetime.timedelta(minutes=2); db_session.commit()
    assert dcs.expire_all(db_session) == 1
    d = _fresh(db_session, door)
    assert d.last_command_result == "node_offline" and d.locked is True


def test_rejected_command_never_changes_the_state(client, db_session, admin_token, door):
    _override(client, admin_token, door, "unlock")
    assert _report(client, True, rejected=True).json()["outcome"] == "rejected"
    d = _fresh(db_session, door)
    assert d.locked is True and d.pending_command is None and d.last_command_result == "rejected"


def test_duplicate_acknowledgment_is_harmless(client, db_session, admin_token, door):
    _override(client, admin_token, door, "unlock")
    assert _report(client, False).json()["outcome"] == "confirmed"
    assert _report(client, False).json()["outcome"] == "updated"          # second copy: no second confirmation
    d = _fresh(db_session, door)
    assert d.locked is False and d.last_command_result == "confirmed"


def test_stale_report_is_ignored(client, db_session, admin_token, door):
    now = datetime.datetime.utcnow()
    assert _report(client, True, observed_at=(now - datetime.timedelta(seconds=1)).isoformat()).json()["outcome"] == "updated"
    _override(client, admin_token, door, "unlock")
    old = (now - datetime.timedelta(seconds=30)).isoformat()
    assert _report(client, False, observed_at=old).json()["outcome"] == "stale"
    d = _fresh(db_session, door)
    assert d.locked is True and d.pending_command == "unlock"


def test_report_older_than_the_command_cannot_confirm_it(client, db_session, admin_token, door):
    _override(client, admin_token, door, "unlock")
    d = _fresh(db_session, door)
    before = d.pending_since - datetime.timedelta(seconds=5)
    out = _report(client, False, observed_at=before.isoformat()).json()
    assert out["outcome"] == "updated" and out["pending"] == "unlock"     # state follows the node, command still waits


def test_new_command_replaces_a_pending_one(client, db_session, admin_token, door):
    _override(client, admin_token, door, "unlock")
    _override(client, admin_token, door, "lock")
    assert _fresh(db_session, door).pending_command == "lock"
    assert _report(client, True).json()["outcome"] == "confirmed"


def test_mqtt_lock_status_payloads(db_session, door):
    dcs.issue(db_session, door, "unlock"); db_session.commit()
    assert dcs.handle_lock_status(db_session, door, "unlocked") == "confirmed"
    assert door.locked is False
    dcs.issue(db_session, door, "lock")
    assert dcs.handle_lock_status(db_session, door, '{"rejected": true}') == "rejected"
    assert door.locked is False and door.last_command_result == "rejected"
    dcs.issue(db_session, door, "lock")
    assert dcs.handle_lock_status(db_session, door, '{"locked": true}') == "confirmed"
    assert dcs.handle_lock_status(db_session, door, "garbage") == "ignored"


def test_staff_cannot_issue_or_confirm(client, db_session, instructor_token, door):
    assert _override(client, instructor_token, door, "unlock").status_code == 403
    assert client.post("/api/face/node/lock_state", json={"door_code": "P1", "locked": False}).status_code == 403
    assert _fresh(db_session, door).locked is True


def test_override_makes_no_hardware_call_in_tests(client, admin_token, door):
    assert _override(client, admin_token, door, "unlock").json()["mqtt_delivered"] is False   # MQTT disabled in tests
