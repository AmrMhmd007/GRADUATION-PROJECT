"""Door Monitor: in-memory events + camera relay, admin-only, frames only while watched."""
from app import models
from app.config import settings
from app.services import door_monitor_service as mon

JPEG = b"\xff\xd8\xff\xe0" + b"0" * 100


def _h(t): return {"Authorization": f"Bearer {t}"}


def _setup(db):
    d = models.Door(code="MON1", name="Mon Room", building="B", fail_mode="secure", online=True, locked=True)
    db.add(d); db.commit(); db.refresh(d)
    mon.reset()
    return d


def _node(monkeypatch):
    monkeypatch.setattr(settings, "FACE_NODE_API_KEY", "k" * 24)
    return {"X-Node-Key": "k" * 24}


def test_frames_dropped_unless_watched_then_served_to_admin_only(client, admin_token, instructor_token, db_session, monkeypatch):
    d = _setup(db_session); nk = _node(monkeypatch)
    r = client.post("/api/face/node/monitor", headers=nk, json={"door_code": "MON1", "events": []})
    assert r.json() == {"stream": False}
    assert client.post("/api/face/node/monitor/frame?door_code=MON1", headers=nk, content=JPEG).json() == {"stored": False}
    assert client.get(f"/api/monitor/doors/{d.door_id}/frame", headers=_h(admin_token)).status_code == 204
    assert client.post(f"/api/monitor/doors/{d.door_id}/watch", headers=_h(admin_token)).status_code == 200
    assert client.post("/api/face/node/monitor", headers=nk, json={"door_code": "MON1"}).json() == {"stream": True}
    assert client.post("/api/face/node/monitor/frame?door_code=MON1", headers=nk, content=JPEG).json() == {"stored": True}
    g = client.get(f"/api/monitor/doors/{d.door_id}/frame", headers=_h(admin_token))
    assert g.status_code == 200 and g.content == JPEG and g.headers["cache-control"] == "no-store"
    assert client.get(f"/api/monitor/doors/{d.door_id}/frame", headers=_h(instructor_token)).status_code in (401, 403)
    assert client.get(f"/api/monitor/doors/{d.door_id}/frame").status_code in (401, 403)
    client.post(f"/api/monitor/doors/{d.door_id}/stop", headers=_h(admin_token))
    assert client.get(f"/api/monitor/doors/{d.door_id}/frame", headers=_h(admin_token)).status_code == 204


def test_node_endpoints_need_key_and_valid_jpeg(client, db_session, monkeypatch):
    _setup(db_session); nk = _node(monkeypatch)
    assert client.post("/api/face/node/monitor", json={"door_code": "MON1"}).status_code == 403
    assert client.post("/api/face/node/monitor/frame?door_code=MON1", headers={"X-Node-Key": "bad"}, content=JPEG).status_code == 403
    assert client.post("/api/face/node/monitor/frame?door_code=MON1", headers=nk, content=b"notjpeg").status_code == 400
    assert client.post("/api/face/node/monitor/frame?door_code=MON1", headers=nk, content=JPEG + b"0" * 400_000).status_code == 400


def test_events_and_auto_camera_on_face_detected(client, admin_token, db_session, monkeypatch):
    d = _setup(db_session); nk = _node(monkeypatch)
    ev = {"door_code": "MON1", "events": [{"kind": "face_detected", "text": "x"}]}
    assert client.post("/api/face/node/monitor", headers=nk, json=ev).json() == {"stream": False}   # not armed: stays off
    s = client.get(f"/api/monitor/doors/{d.door_id}?auto=true", headers=_h(admin_token)).json()
    assert s["armed"] is True and s["node_online"] is True and len(s["events"]) == 1
    assert client.post("/api/face/node/monitor", headers=nk, json=ev).json() == {"stream": True}    # armed: opens at once
    s2 = client.get(f"/api/monitor/doors/{d.door_id}?since={s['seq']}", headers=_h(admin_token)).json()
    assert s2["watching"] is True and [e["kind"] for e in s2["events"]] == ["face_detected"]
    client.post("/api/face/node/monitor", headers=nk, json={"door_code": "MON1", "events": [{"kind": "bogus", "text": "x"}]})
    assert client.get(f"/api/monitor/doors/{d.door_id}", headers=_h(admin_token)).json()["seq"] == s2["seq"]


def test_watch_is_audited_once_and_expires(client, admin_token, db_session):
    d = _setup(db_session)
    for _ in range(3):
        client.post(f"/api/monitor/doors/{d.door_id}/watch", headers=_h(admin_token))
    n = db_session.query(models.AuditLog).filter_by(action="live_view_start").count()
    assert n == 1
    mon.watch("MON1", now=1000.0)
    assert mon.put_frame("MON1", JPEG, now=1010.0) is True
    assert mon.get_frame("MON1", now=1010.0 + 7) is None            # stale
    assert mon.put_frame("MON1", JPEG, now=1000.0 + mon.WATCH_TTL + 1) is False   # watch expired


def test_kill_switch(client, admin_token, db_session, monkeypatch):
    d = _setup(db_session); nk = _node(monkeypatch)
    monkeypatch.setattr(settings, "DOOR_LIVE_VIEW_ENABLED", False)
    assert client.post(f"/api/monitor/doors/{d.door_id}/watch", headers=_h(admin_token)).status_code == 403
    assert client.post("/api/face/node/monitor", headers=nk, json={"door_code": "MON1"}).json() == {"stream": False}
    assert client.post("/api/face/node/monitor/frame?door_code=MON1", headers=nk, content=JPEG).status_code == 400
