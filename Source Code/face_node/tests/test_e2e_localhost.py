"""Real end-to-end on localhost (no mocks of the backend): real uvicorn + real SQLite temp DB,
real image enrollment over HTTP, then the Pi node pipeline (real dlib embedding) against it.
Hardware (camera, relay) is faked; everything else is the production code path."""
import io
import os
import pathlib
import socket
import sqlite3
import subprocess
import sys
import time

import numpy as np
import pytest
import requests

pytest.importorskip("dlib")
skdata = pytest.importorskip("skimage.data")
from PIL import Image  # noqa: E402

import aiu_face_core as core  # noqa: E402
from backend_client import BackendClient  # noqa: E402
from face_door_node import FaceDoorNode  # noqa: E402
from node_config import load_config  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
KEY = "e2e-node-key-" + "x" * 30
server_env = None


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("e2e")
    port = free_port()
    from cryptography.fernet import Fernet
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{tmp}/e2e.db", "DISABLE_MQTT": "true", "JWT_SECRET": "e2e-secret",
           "FACE_NODE_API_KEY": KEY, "FACE_EMBEDDING_PROVIDER": "dlib", "FACE_ALLOW_SIMULATED_AT_DOOR": "false",
           "CREDENTIAL_ENCRYPTION_KEY": Fernet.generate_key().decode(), "CREDENTIAL_INDEX_KEY": "e2e-index-key",
           "PYTHONDONTWRITEBYTECODE": "1",
           "FACE_STORE_ENROLLMENT_PHOTO": "true", "FACE_PROFILE_DIR": str(tmp / "backend-profiles")}
    seed = (
        "from app.database import Base, engine, SessionLocal\nfrom app import models, security\n"
        "Base.metadata.create_all(bind=engine)\ndb = SessionLocal()\n"
        "u = models.User(name='E2E', email='e2e@example.edu', role='doctor', status='active', password_hash=security.hash_password('pw123456'))\n"
        "db.add(u); db.flush()\nd = models.Door(code='E2E1', name='E2E door', building='B', fail_mode='secure', online=True, locked=True)\n"
        "db.add(d); db.flush()\ndb.add(models.Zone(name='E2E', zone_type='CLASSROOM', door_id=d.door_id, floor='1', capacity=10))\n"
        "db.add(models.DoorAssignment(door_id=d.door_id, instructor_id=u.user_id)); db.commit()\n")
    subprocess.run([sys.executable, "-c", seed], cwd=BACKEND, env=env, check=True)
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
                            cwd=BACKEND, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    url = f"http://127.0.0.1:{port}"
    for _ in range(80):
        try:
            if requests.get(url + "/health", timeout=1).status_code == 200:
                break
        except requests.RequestException:
            time.sleep(0.25)
    else:
        proc.kill(); pytest.fail("backend did not start")
    global server_env
    server_env = env
    yield url, tmp / "e2e.db"
    proc.terminate(); proc.wait(timeout=10)


class Lock:
    def __init__(self): self.n = 0
    def unlock(self, s): self.n += 1; return True


class Live:
    def __init__(self, ok): self.ok = ok
    def add(self, f): pass
    def passed(self): return self.ok


class Cam:
    def __init__(self, f): self.f = f
    def read(self): return self.f.copy()


def node_for(url, frame, live_ok=True, key=KEY, store=None, profiles=None):
    cfg = load_config({"AIU_BACKEND_URL": url, "AIU_DOOR_CODE": "E2E1", "FACE_NODE_API_KEY": key, "AIU_REQUEST_TIMEOUT": "10"})
    t = {"v": 0.0}
    def clock(): t["v"] += 1.0; return t["v"]
    lock = Lock()
    return FaceDoorNode(cfg, Cam(frame), lock, BackendClient(cfg), liveness_factory=lambda: Live(live_ok), sleep=lambda s: None, clock=clock, store=store, profiles=profiles), lock


def test_enroll_by_phone_then_recognise_at_door(server):
    url, dbfile = server
    face = Image.fromarray(skdata.astronaut()).crop((90, 20, 330, 260)).resize((480, 480), Image.LANCZOS)
    buf = io.BytesIO(); face.save(buf, "JPEG", quality=92)
    tok = requests.post(url + "/api/auth/login", json={"email": "e2e@example.edu", "password": "pw123456"}).json()["access_token"]
    H = {"Authorization": "Bearer " + tok}
    caps = requests.get(url + "/api/face/capabilities", headers=H).json()
    assert caps["real_enrollment_available"] is True
    r = requests.post(url + "/api/face/me/enroll-image", headers=H, files={"file": ("p.jpg", buf.getvalue(), "image/jpeg")},
                      data={"consent": "true", "consent_version": caps["consent_version"]})
    assert r.status_code == 201 and r.json()["status"] == "ENROLLED" and r.json()["source"] == "REAL", r.text
    assert "profile_code" not in r.json()

    # a slightly different capture of the same person (different light, small rotation) at the door
    door_frame = np.asarray(Image.fromarray(np.clip(np.asarray(face, float) * 0.85 + 10, 0, 255).astype(np.uint8)).rotate(2), dtype=np.uint8)

    n, lock = node_for(url, door_frame, live_ok=True)
    out = n.attempt()
    assert out.result == "granted" and lock.n == 1 and out.unlocked is True
    db = sqlite3.connect(dbfile)
    assert db.execute("select locked from doors where code='E2E1'").fetchone()[0] == 0       # ack confirmed physical unlock
    assert db.execute("select result, method from access_events order by event_id desc limit 1").fetchone() == ("granted", "face")

    # Pi syncs the template cache from the backend, recognises the person LOCALLY and sends the id as a claim
    from template_store import TemplateStore
    store = TemplateStore(str(dbfile.parent / "pi-templates.enc"), KEY)
    from profile_store import ProfileStore
    profiles = ProfileStore(str(dbfile.parent / "pi-profiles"), KEY)
    n, lock = node_for(url, door_frame, store=store, profiles=profiles)
    assert n.sync_templates() is True and len(store) == 1 and n.sync_templates() is False     # second poll: unchanged
    # profile folder named by the automatic code, with the single enrollment photo (encrypted on the Pi)
    folders = [d for d in os.listdir(dbfile.parent / "pi-profiles")]
    assert folders == ["E2E"]                                       # named after the user in the software
    assert profiles.read_photo(folders[0]).startswith(b"\xff\xd8")
    assert not (dbfile.parent / "pi-profiles" / folders[0] / "photo.enc").read_bytes().startswith(b"\xff\xd8")
    # a NEW staff account appears on the Pi automatically (folder created before they enrol)
    seed2 = ("from app.database import SessionLocal\nfrom app import models, security\ndb = SessionLocal()\n"
             "db.add(models.User(name='New TA', email='newta@example.edu', role='instructor', status='active', password_hash=security.hash_password('pw123456')))\ndb.commit()\n")
    subprocess.run([sys.executable, "-c", seed2], cwd=BACKEND, env=server_env, check=True)
    assert n.sync_templates() is True
    assert sorted(os.listdir(dbfile.parent / "pi-profiles")) == ["E2E", "New_TA"]
    db.execute("update doors set locked=1 where code='E2E1'"); db.commit()
    sent = []
    orig = n.client.verify
    n.client.verify = lambda **kw: (sent.append(kw.get("claimed_user_id")), orig(**kw))[1]
    assert n.attempt().result == "granted" and sent[0] is not None and sent[0] == store._ids[0] and lock.n == 1

    # a poisoned Pi cache that labels this face as ANOTHER person is caught by the backend
    liar = TemplateStore(str(dbfile.parent / "liar.enc"), KEY)
    snapshot = requests.get(url + "/api/face/node/templates", headers={"X-Node-Key": KEY}).json()
    snapshot["templates"][0]["user_id"] = 9999
    liar.update_from_backend(snapshot)
    db.execute("update doors set locked=1 where code='E2E1'"); db.commit()
    n, lock = node_for(url, door_frame, store=liar)
    assert n.attempt().result == "denied" and lock.n == 0

    # same person, liveness not established -> backend denies, door stays locked
    db.execute("update doors set locked=1 where code='E2E1'"); db.commit()
    n, lock = node_for(url, door_frame, live_ok=False)
    assert n.attempt().result == "liveness_failed" and lock.n == 0

    # nobody in front of the camera
    n, lock = node_for(url, np.full((480, 480, 3), 110, dtype=np.uint8))
    assert n.attempt().result == "no_face" and lock.n == 0

    # wrong node key
    n, lock = node_for(url, door_frame, key="wrong-key-" + "y" * 30)
    assert n.attempt().result == "backend_error" and lock.n == 0

    # backend down
    n, lock = node_for("http://127.0.0.1:1", door_frame)
    assert n.attempt().result == "backend_error" and lock.n == 0

    # enrolment can be revoked and the same face is then refused
    assert requests.post(url + "/api/face/me/revoke", headers=H, json={}).status_code == 200
    n, lock = node_for(url, door_frame, live_ok=True)
    assert n.attempt().result == "denied" and lock.n == 0
