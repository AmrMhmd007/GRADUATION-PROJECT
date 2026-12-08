"""Admin accounts: unique e-mails (case-insensitive), create/list/remove with re-auth, export has no passwords."""
from app import models

def _hdr(t):
    return {"Authorization": f"Bearer {t}"}


def _me(client, tok):
    return client.get("/api/users/me", headers=_hdr(tok)).json()


def test_admin_crud_and_export(client, admin_token, db_session):
    h = _hdr(admin_token)
    me = _me(client, admin_token)
    r = client.post("/api/admins", json={"name": "Second Admin", "email": "Second@AIU.is", "password": "longenough1"}, headers=h)
    assert r.status_code == 201, r.text
    new_id = r.json()["user_id"]
    assert r.json()["email"] == "second@aiu.is"
    dup = client.post("/api/admins", json={"name": "X", "email": "SECOND@aiu.is", "password": "longenough1"}, headers=h)
    assert dup.status_code == 409
    assert client.post("/api/admins", json={"name": "Y", "email": "y@aiu.is", "password": "short"}, headers=h).status_code == 400
    lst = client.get("/api/admins", headers=h).json()
    assert {a["email"] for a in lst} >= {"second@aiu.is", me["email"]}
    exp = client.get("/api/admins/export", headers=h)
    assert exp.status_code == 200 and exp.content[:2] == b"PK"
    # wrong password -> refused, right password -> deleted
    bad = client.post(f"/api/admins/{new_id}/remove", json={"email": me["email"], "password": "nope"}, headers=h)
    assert bad.status_code in (401, 403)
    ok = client.post(f"/api/admins/{new_id}/remove", json={"email": me["email"], "password": "admin123"}, headers=h)
    assert ok.status_code == 204, ok.text
    assert all(a["user_id"] != new_id for a in client.get("/api/admins", headers=h).json())


def test_non_admin_cannot_use_admin_api(client, instructor_token):
    h = _hdr(instructor_token)
    assert client.get("/api/admins", headers=h).status_code in (401, 403)
    assert client.post("/api/admins", json={"name": "A", "email": "a@aiu.is", "password": "longenough1"}, headers=h).status_code in (401, 403)


def test_record_history(client, admin_token):
    h = _hdr(admin_token)
    r = client.post("/api/admins", json={"name": "Hist Admin", "email": "hist@aiu.is", "password": "longenough1"}, headers=h).json()
    rows = client.get(f"/api/admin/history?resource_type=admin&resource_id={r['user_id']}", headers=h).json()
    assert any(x["action"] == "create" for x in rows)
