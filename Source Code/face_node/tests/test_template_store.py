import os
import stat

import numpy as np
import pytest

from backend_client import BackendClient, BackendError
from face_door_node import FaceDoorNode
from node_config import load_config
from template_store import TemplateStore

KEY = "k" * 40
MV = "dlib-resnet-v1-128d"


def unit(seed, dim=128):
    v = np.random.default_rng(seed).normal(size=dim)
    return (v / np.linalg.norm(v)).tolist()


def near(vec, cos, seed=99):
    v = np.array(vec)
    o = np.random.default_rng(seed).normal(size=len(v)); o -= o.dot(v) * v; o /= np.linalg.norm(o)
    return (cos * v + np.sqrt(1 - cos ** 2) * o).tolist()


def snap(people, etag="e1", thr=0.92, margin=0.02):
    return {"etag": etag, "model_version": MV, "match_threshold": thr, "ambiguity_margin": margin,
            "templates": [{"face_id": i + 1, "user_id": uid, "name": name, "embedding": emb} for i, (uid, name, emb) in enumerate(people)]}


@pytest.fixture
def store(tmp_path):
    return TemplateStore(str(tmp_path / "t" / "templates.enc"), KEY)


def test_empty_store_matches_nobody(store):
    assert store.identify(unit(1), MV) is None and len(store) == 0


def test_identify_threshold_ambiguity_and_model(store):
    a, b = unit(1), unit(2)
    store.update_from_backend(snap([(7, "Dr. Hana", a), (8, "TA Omar", b)]))
    assert store.identify(near(a, 0.99), MV)[:2] == (7, "Dr. Hana")
    assert store.identify(near(a, 0.90), MV) is None                 # below threshold
    assert store.identify(unit(3), MV) is None                       # stranger
    assert store.identify(near(a, 0.99), "other-model") is None
    twin = near(a, 0.995)
    store.update_from_backend(snap([(7, "Dr. Hana", a), (9, "Twin", twin)], etag="e2"))
    assert store.identify(a, MV) is None                             # ambiguous between two people


def test_cache_is_encrypted_private_atomic_and_survives_restart(tmp_path):
    path = str(tmp_path / "templates.enc")
    s1 = TemplateStore(path, KEY)
    emb = unit(5)
    s1.update_from_backend(snap([(7, "Dr. Hana", emb)]))
    raw = open(path, "rb").read()
    assert b"Hana" not in raw and str(emb[0])[:8].encode() not in raw
    if os.name == "posix":
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert [f for f in os.listdir(tmp_path) if f.startswith(".tpl-")] == []
    assert TemplateStore(path, KEY).identify(near(emb, 0.99), MV)[0] == 7
    assert len(TemplateStore(path, "different-key" + "z" * 30)) == 0          # copied file is useless without the key


def test_corrupt_cache_fails_closed(tmp_path):
    path = tmp_path / "templates.enc"
    path.write_bytes(b"garbage")
    s = TemplateStore(str(path), KEY)
    assert len(s) == 0 and s.identify(unit(1), MV) is None


def test_unchanged_and_malformed_snapshots(store):
    store.update_from_backend(snap([(7, "A", unit(1))]))
    assert store.update_from_backend({"etag": "e1", "unchanged": True}) is False and len(store) == 1
    with pytest.raises(ValueError):
        store.update_from_backend({"etag": "x", "templates": "nope"})
    assert len(store) == 1


# ---- node integration ------------------------------------------------------------------------
class FC:
    def __init__(self, reply=None, error=None):
        self.reply, self.error, self.sent, self.etags = reply, error, [], []
    def fetch_templates(self, known_etag=None):
        self.etags.append(known_etag)
        if self.error: raise self.error
        return self.reply
    def verify(self, **kw): self.sent.append(kw); return {"decision": "DENY", "reason": "x"}
    def ack(self, *a): return True
    def report_node_fault(self, s): pass


def _node(store, client):
    cfg = load_config({"AIU_BACKEND_URL": "http://h:1", "AIU_DOOR_CODE": "D", "FACE_NODE_API_KEY": KEY})
    return FaceDoorNode(cfg, camera=None, lock=None, client=client, store=store)


def test_sync_updates_then_reports_unchanged_and_survives_outage(store):
    s = snap([(7, "A", unit(1))])
    c = FC(s)
    n = _node(store, c)
    assert n.sync_templates() is True and len(store) == 1
    c.reply = {"etag": "e1", "unchanged": True}
    assert n.sync_templates() is False and c.etags[-1] == "e1"
    c.error = BackendError("down")
    assert n.sync_templates() is False and len(store) == 1                   # old cache kept
    c.error, c.reply = None, {"etag": "bad", "templates": 5}
    assert n.sync_templates() is False and len(store) == 1                   # malformed reply ignored
