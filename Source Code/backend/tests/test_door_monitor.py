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


def test_node_heartbeat_marks_door_online_and_clears_offline_alert(client, db_session, monkeypatch):
    d = _setup(db_session); nk = _node(monkeypatch)
    d.online = False
    db_session.add(models.Alert(door_id=d.door_id, type="offline", severity="WARNING")); db_session.commit()
    client.post("/api/face/node/monitor", headers=nk, json={"door_code": "MON1"})
    db_session.expire_all()
    assert db_session.get(models.Door, d.door_id).online is True
    assert db_session.query(models.Alert).filter_by(type="offline", resolved=False).count() == 0


def test_request_access_not_duplicated_and_resolved_on_grant(client, db_session):
    from app import security
    d = _setup(db_session)
    u = models.User(name="Req Doc", email="req.doc@example.edu", role="doctor", password_hash=security.hash_password("pw123456"))
    db_session.add(u); db_session.commit()
    tok = client.post("/api/auth/login", json={"email": u.email, "password": "pw123456"}).json()["access_token"]
    a1 = client.post(f"/api/doors/{d.door_id}/request-access", headers=_h(tok)).json()
    a2 = client.post(f"/api/doors/{d.door_id}/request-access", headers=_h(tok)).json()
    assert a1["alert_id"] == a2["alert_id"]
    from app.services import door_heartbeat
    door_heartbeat.resolve_access_requests(db_session, d.door_id, u.user_id)
    db_session.expire_all()
    assert db_session.query(models.Alert).filter_by(type="access_requested", resolved=False).count() == 0


def test_node_schedule_arms_for_slot_and_permanent(client, db_session, monkeypatch):
    import datetime
    from app import security
    d = _setup(db_session); nk = _node(monkeypatch)
    monkeypatch.setattr(settings, "CAMPUS_TIMEZONE", "UTC")
    get = lambda: client.get("/api/face/node/schedule?door_code=MON1", headers=nk).json()
    assert get()["armed"] is False
    u = models.User(name="Sch Doc", email="sch.doc@example.edu", role="doctor", password_hash=security.hash_password("pw123456"))
    db_session.add(u); db_session.commit()
    now = datetime.datetime.utcnow()
    start = (now + datetime.timedelta(minutes=1)).time().replace(second=0, microsecond=0)
    end = (now + datetime.timedelta(minutes=30)).time().replace(second=0, microsecond=0)
    if start < end:       # (skip the midnight edge case)
        db_session.add(models.AccessWindow(door_id=d.door_id, user_id=u.user_id, recurring=True,
                                           day_of_week=now.weekday(), start_time=start, end_time=end)); db_session.commit()
        assert get()["armed"] is True                     # starts within 2 minutes
    assert client.get("/api/face/node/schedule?door_code=MON1").status_code == 403
    assert client.get("/api/face/node/schedule?door_code=NOPE", headers=nk).status_code == 404
