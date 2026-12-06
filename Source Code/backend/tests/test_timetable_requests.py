"""Doctors/TAs propose a timetable; an admin approves it -> recurring access windows."""
from app import models, security


def _h(t): return {"Authorization": f"Bearer {t}"}


def _door(db, code, cat="access_service"):
    d = models.Door(code=code, name=f"Room {code}", building="B", fail_mode="secure", category=cat, online=True, locked=True)
    db.add(d); db.commit(); db.refresh(d)
    return d


def _staff(db, name="Req Staff", role="doctor"):
    u = models.User(name=name, email=f"{name.lower().replace(' ', '.')}@example.edu", role=role,
                    password_hash=security.hash_password("pw123456"))
    db.add(u); db.commit(); db.refresh(u)
    return u


def _login(client, u):
    return client.post("/api/auth/login", json={"email": u.email, "password": "pw123456"}).json()["access_token"]


def _row(d, day=1, s="09:00", e="11:00"):
    return {"door_id": d.door_id, "day_of_week": day, "start_time": s, "end_time": e}


def test_full_flow_request_approve_applies_windows(client, admin_token, db_session):
    a = _door(db_session, "RQ1"); _door(db_session, "RQ-main", cat="critical")
    u = _staff(db_session); tok = _login(client, u)
    mine = client.get("/api/timetable-requests/mine", headers=_h(tok)).json()
    codes = [r["code"] for r in mine["rooms"]]
    assert "RQ1" in codes and "RQ-main" not in codes                     # rooms only, not main doors
    r = client.post("/api/timetable-requests", headers=_h(tok), json={"entries": [_row(a), _row(a, 3)], "note": "Fall"})
    assert r.status_code == 201 and r.json()["status"] == "pending"
    assert client.get(f"/api/staff/{u.user_id}/timetable", headers=_h(admin_token)).json()["entries"] == []   # nothing yet
    pend = client.get("/api/timetable-requests", headers=_h(admin_token)).json()
    assert [p["user_email"] for p in pend] == [u.email]
    ap = client.post(f"/api/timetable-requests/{pend[0]['request_id']}/approve", headers=_h(admin_token), json={})
    assert ap.status_code == 200 and ap.json()["status"] == "approved"
    entries = client.get(f"/api/staff/{u.user_id}/timetable", headers=_h(admin_token)).json()["entries"]
    assert [(e["day_of_week"], e["door_code"]) for e in entries] == [(1, "RQ1"), (3, "RQ1")]
    assert client.post(f"/api/timetable-requests/{pend[0]['request_id']}/approve", headers=_h(admin_token), json={}).status_code == 400


def test_reject_and_replace_and_cancel(client, admin_token, db_session):
    a = _door(db_session, "RQ2"); u = _staff(db_session, "Rej Staff"); tok = _login(client, u)
    r1 = client.post("/api/timetable-requests", headers=_h(tok), json={"entries": [_row(a)]}).json()
    r2 = client.post("/api/timetable-requests", headers=_h(tok), json={"entries": [_row(a, 2)]}).json()
    mine = client.get("/api/timetable-requests/mine", headers=_h(tok)).json()["requests"]
    assert {m["request_id"]: m["status"] for m in mine} == {r1["request_id"]: "cancelled", r2["request_id"]: "pending"}
    rej = client.post(f"/api/timetable-requests/{r2['request_id']}/reject", headers=_h(admin_token), json={"note": "clash"})
    assert rej.json()["status"] == "rejected" and rej.json()["decision_note"] == "clash"
    assert client.get(f"/api/staff/{u.user_id}/timetable", headers=_h(admin_token)).json()["entries"] == []
    r3 = client.post("/api/timetable-requests", headers=_h(tok), json={"entries": [_row(a)]}).json()
    assert client.delete(f"/api/timetable-requests/{r3['request_id']}", headers=_h(tok)).status_code == 204


def test_validation_and_permissions(client, admin_token, instructor_token, db_session):
    a = _door(db_session, "RQ3"); u = _staff(db_session, "Perm Staff"); tok = _login(client, u)
    bad = lambda rows: client.post("/api/timetable-requests", headers=_h(tok), json={"entries": rows}).status_code
    assert bad([]) == 400
    assert bad([_row(a, s="12:00", e="10:00")]) == 400
    assert bad([{**_row(a), "door_id": 99999}]) == 404
    assert client.post("/api/timetable-requests", headers=_h(admin_token), json={"entries": [_row(a)]}).status_code == 403   # admins use the editor
    other = _staff(db_session, "Other Staff"); ot = _login(client, other)
    rid = client.post("/api/timetable-requests", headers=_h(tok), json={"entries": [_row(a)]}).json()["request_id"]
    assert client.delete(f"/api/timetable-requests/{rid}", headers=_h(ot)).status_code == 404            # not theirs
    assert client.post(f"/api/timetable-requests/{rid}/approve", headers=_h(ot), json={}).status_code in (401, 403)
    assert client.get("/api/timetable-requests", headers=_h(tok)).status_code in (401, 403)
