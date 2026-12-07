"""Unit tests for the Pi door node (no hardware, no network). Run: pytest face_node/tests"""
import io
import os
import stat

import numpy as np
import pytest
import requests

pytest.importorskip("dlib")
skdata = pytest.importorskip("skimage.data")
from PIL import Image  # noqa: E402

import aiu_face_core as core  # noqa: E402
import liveness  # noqa: E402
from backend_client import BackendClient, BackendError  # noqa: E402
from camera import CameraError  # noqa: E402
from face_door_node import FaceDoorNode  # noqa: E402
from lock import DryRunLock, GpioRelayLock  # noqa: E402
from node_config import ConfigError, load_config  # noqa: E402

ENV = {"AIU_BACKEND_URL": "http://172.20.10.4:8000", "AIU_DOOR_CODE": "LAB301", "FACE_NODE_API_KEY": "k" * 40}


def cfg(**over):
    return load_config({**ENV, **{k: str(v) for k, v in over.items()}})


# ------------------------------------------------------------------ config
def test_config_requires_key_door_and_valid_url(tmp_path):
    with pytest.raises(ConfigError):
        load_config({**ENV, "FACE_NODE_API_KEY": ""})
    with pytest.raises(ConfigError):
        load_config({**ENV, "AIU_DOOR_CODE": ""})
    for bad in ("ftp://x", "172.20.10.4:8000", "http://u:p@h:1", "http://h:1/path", "javascript:1"):
        with pytest.raises(ConfigError):
            load_config({**ENV, "AIU_BACKEND_URL": bad})
    with pytest.raises(ConfigError):
        load_config({**ENV, "AIU_REQUIRE_HTTPS": "true"})
    assert "kkkk" not in repr(cfg())


def test_key_file_must_be_private(tmp_path):
    f = tmp_path / "node.key"
    f.write_text("secret-key-value\n")
    os.chmod(f, 0o644)
    env = {k: v for k, v in ENV.items() if k != "FACE_NODE_API_KEY"}
    with pytest.raises(ConfigError):
        load_config({**env, "AIU_NODE_KEY_FILE": str(f)})
    os.chmod(f, 0o600)
    assert load_config({**env, "AIU_NODE_KEY_FILE": str(f)}).node_key == "secret-key-value"


# ------------------------------------------------------------------ backend client
class FakeResp:
    def __init__(self, status=200, body=None, text_ok=True):
        self.status_code, self._b, self._ok = status, body, text_ok

    def json(self):
        if not self._ok:
            raise ValueError("no json")
        return self._b


class FakeSession:
    def __init__(self, resp=None, exc=None):
        self.headers, self.resp, self.exc, self.calls = {}, resp, exc, []

    def post(self, url, json=None, timeout=None, allow_redirects=None):
        self.calls.append((url, json, timeout, allow_redirects))
        if self.exc:
            raise self.exc
        return self.resp


def test_client_sends_key_header_embedding_only_no_image_and_no_redirects():
    s = FakeSession(FakeResp(200, {"decision": "DENY", "reason": "x"}))
    c = BackendClient(cfg(), s)
    c.verify(embedding=[0.1] * 128, quality=0.9, liveness_passed=True, model_version=core.MODEL_VERSION)
    url, body, timeout, redirects = s.calls[0]
    assert url.endswith("/api/face/node/verify") and s.headers["X-Node-Key"] == "k" * 40
    assert set(body) == {"door_code", "node_id", "node_status", "embedding", "quality", "liveness_passed", "model_version"}
    assert redirects is False and timeout == 5.0
    assert not any("image" in k or "photo" in k or "frame" in k for k in body)


@pytest.mark.parametrize("resp,exc", [
    (None, requests.exceptions.ConnectTimeout()), (None, requests.exceptions.ConnectionError()),
    (FakeResp(403), None), (FakeResp(500), None), (FakeResp(302), None), (FakeResp(200, None, text_ok=False), None),
    (FakeResp(200, ["GRANT"]), None), (FakeResp(200, {"decision": "grant"}), None), (FakeResp(200, {"decision": "MAYBE"}), None),
    (FakeResp(200, {"decision": "GRANT"}), None), (FakeResp(200, {"decision": "GRANT", "event_id": "7"}), None),
])
def test_client_fails_closed(resp, exc):
    c = BackendClient(cfg(), FakeSession(resp, exc))
    with pytest.raises(BackendError):
        c.verify(embedding=[0.1] * 128, quality=0.9, liveness_passed=True, model_version="m")


def test_client_ack_failure_is_reported_not_raised():
    assert BackendClient(cfg(), FakeSession(None, requests.exceptions.ReadTimeout())).ack(1, True) is False
    assert BackendClient(cfg(), FakeSession(FakeResp(200, {"ok": True}))).ack(1, True) is True


# ------------------------------------------------------------------ lock
def test_dryrun_lock_never_claims_it_unlocked():
    assert DryRunLock().unlock(1) is False


def test_gpio_lock_always_relocks_even_on_error(monkeypatch):
    class Dev:
        def __init__(self, *a, **k): self.log = []
        def on(self): self.log.append("on"); raise RuntimeError("relay fault")
        def off(self): self.log.append("off")
        def close(self): pass
    lock = GpioRelayLock(17, device_factory=Dev)
    assert lock.unlock(0) is False and lock._dev.log == ["on", "off"]
    monkeypatch.setattr("lock.time.sleep", lambda s: None)
    class Ok(Dev):
        def on(self): self.log.append("on")
    ok = GpioRelayLock(17, device_factory=Ok)
    assert ok.unlock(0.01) is True and ok._dev.log == ["on", "off"]


# ------------------------------------------------------------------ liveness
def test_blink_detection_on_synthetic_ear_series():
    open_, closed = 0.30, 0.10
    blink = [open_] * 6 + [closed] * 2 + [open_] * 6
    assert liveness.detect_blink(blink) is True
    assert liveness.detect_blink([open_] * 20) is False                  # printed photo: eyes never close
    assert liveness.detect_blink([closed] * 20) is False                 # eyes never open
    assert liveness.detect_blink([open_] * 6 + [closed] * 6) is False    # closed and stays closed
    assert liveness.detect_blink(blink[:5]) is False                     # too few frames
    assert liveness.detect_blink([None] * 20) is False
    assert liveness.detect_blink([0.05] * 4 + [0.02] * 4 + [0.05] * 4) is False   # baseline too low (bad landmarks)


def test_face_must_stay_in_place_during_liveness():
    assert liveness.same_person_position([(100, 100)] * 10, [100] * 10) is True
    assert liveness.same_person_position([(100, 100)] * 5 + [(400, 100)] * 5, [100] * 10) is False
    assert liveness.same_person_position([], []) is False


# ------------------------------------------------------------------ node attempt
@pytest.fixture(scope="module")
def face_frame():
    a = Image.fromarray(skdata.astronaut()).crop((90, 20, 330, 260)).resize((480, 480), Image.LANCZOS)
    return np.asarray(a, dtype=np.uint8)


class FakeCam:
    def __init__(self, frame=None, fail=False):
        self.frame, self.fail = frame, fail

    def read(self):
        if self.fail:
            raise CameraError("unplugged")
        return self.frame.copy()


class FakeLock:
    def __init__(self, result=True): self.calls, self.result = [], result
    def unlock(self, s): self.calls.append(s); return self.result
    def open_for(self, s): self.holds = getattr(self, 'holds', []) + [s]; return self.result


class FakeClient:
    def __init__(self, reply=None, error=None):
        self.reply, self.error, self.verifies, self.acks, self.faults = reply, error, [], [], []
    def verify(self, **kw):
        self.verifies.append(kw)
        if self.error: raise self.error
        return self.reply
    def ack(self, event_id, unlocked): self.acks.append((event_id, unlocked)); return True
    def report_node_fault(self, s): self.faults.append(s)


class StubLive:
    def __init__(self, ok): self.ok = ok
    def add(self, f): pass
    def passed(self): return self.ok


def make(frame, client, lock=None, live_ok=True, **over):
    lock = lock or FakeLock()
    t = {"v": 0.0}
    def clock(): t["v"] += 1.0; return t["v"]
    n = FaceDoorNode(cfg(**over), FakeCam(frame), lock, client, liveness_factory=lambda: StubLive(live_ok),
                     sleep=lambda s: None, clock=clock)
    return n, lock


GRANT = {"decision": "GRANT", "event_id": 41, "reason": "ok"}


def test_grant_unlocks_then_acks_actual_outcome(face_frame):
    client = FakeClient(GRANT)
    n, lock = make(face_frame, client)
    out = n.attempt()
    assert out.result == "granted" and out.unlocked is True and lock.calls == [5.0]
    assert client.acks == [(41, True)]
    v = client.verifies[0]
    assert v["liveness_passed"] is True and v["model_version"] == core.MODEL_VERSION and len(v["embedding"]) == 128


def test_grant_with_failing_relay_acks_unlocked_false(face_frame):
    client = FakeClient(GRANT)
    n, lock = make(face_frame, client, lock=FakeLock(result=False))
    assert n.attempt().unlocked is False and client.acks == [(41, False)]


@pytest.mark.parametrize("reply", [
    {"decision": "DENY", "reason": "Face verified but not authorized"},
    {"decision": "UNAVAILABLE", "reason": "x"},
])
def test_non_grant_never_unlocks(face_frame, reply):
    client = FakeClient(reply)
    n, lock = make(face_frame, client)
    out = n.attempt()
    assert out.result in ("denied", "unavailable") and lock.calls == [] and client.acks == []


def test_backend_timeout_never_unlocks(face_frame):
    n, lock = make(face_frame, FakeClient(error=BackendError("timeout")))
    out = n.attempt()
    assert out.result == "backend_error" and lock.calls == []


def test_camera_failure_reports_fault_and_never_unlocks(face_frame):
    client = FakeClient(GRANT)
    n = FaceDoorNode(cfg(), FakeCam(face_frame, fail=True), lock := FakeLock(), client, sleep=lambda s: None)
    out = n.attempt()
    assert out.result == "camera_error" and client.faults == ["camera_error"] and lock.calls == [] and client.verifies == []


def test_no_face_and_multiple_faces_send_nothing(face_frame):
    blank = np.full((480, 480, 3), 120, dtype=np.uint8)
    client = FakeClient(GRANT)
    n, lock = make(blank, client)
    assert n.attempt().result == "no_face"
    two = np.concatenate([face_frame, face_frame], axis=1)
    n, lock = make(two, client)
    assert n.attempt().result == "multiple_faces"
    assert client.verifies == [] and lock.calls == []


def test_low_quality_is_not_sent(face_frame):
    dark = (face_frame * 0.1).astype(np.uint8)
    client = FakeClient(GRANT)
    n, lock = make(dark, client)
    assert n.attempt().result in ("low_quality", "no_face") and client.verifies == [] and lock.calls == []


def test_liveness_failure_is_reported_honestly(face_frame):
    client = FakeClient({"decision": "DENY", "reason": "Liveness check failed or not performed"})
    n, lock = make(face_frame, client, live_ok=False)
    out = n.attempt()
    assert client.verifies[0]["liveness_passed"] is False and out.result == "liveness_failed" and lock.calls == []


def test_liveness_mode_none_never_claims_liveness(face_frame):
    client = FakeClient({"decision": "DENY", "reason": "x"})
    n, _ = make(face_frame, client, AIU_LIVENESS_MODE="none")
    n.attempt()
    assert client.verifies[0]["liveness_passed"] is False


def test_node_never_writes_images_or_embeddings(face_frame, tmp_path, monkeypatch, caplog):
    monkeypatch.chdir(tmp_path)
    client = FakeClient(GRANT)
    n, _ = make(face_frame, client)
    with caplog.at_level("DEBUG"):
        n.attempt()
    assert list(tmp_path.iterdir()) == []
    emb = client.verifies[0]["embedding"]
    assert repr(emb[0])[:9] not in caplog.text


# ---- claimed identity from the local cache ---------------------------------------------------
def test_node_sends_local_match_as_claim_but_unlocks_only_on_backend_grant(face_frame, tmp_path):
    from template_store import TemplateStore
    emb = core.analyze_single_face(face_frame).embedding
    store = TemplateStore(str(tmp_path / "t.enc"), "k" * 40)
    store.update_from_backend({"etag": "e", "model_version": core.MODEL_VERSION, "match_threshold": 0.94, "ambiguity_margin": 0.02,
                               "templates": [{"face_id": 1, "user_id": 7, "name": "Dr. Hana", "embedding": emb}]})
    client = FakeClient({"decision": "DENY", "reason": "Identity claimed by the door node does not match the face"})
    n, lock = make(face_frame, client)
    n.store = store
    out = n.attempt()
    assert client.verifies[0]["claimed_user_id"] == 7 and lock.calls == [] and out.result == "denied"
    assert "embedding" in client.verifies[0] and not any("image" in k for k in client.verifies[0])


def test_node_sends_no_claim_when_cache_is_empty_or_unsure(face_frame, tmp_path):
    from template_store import TemplateStore
    client = FakeClient({"decision": "DENY", "reason": "x"})
    n, _ = make(face_frame, client)
    n.store = TemplateStore(str(tmp_path / "t.enc"), "k" * 40)
    n.attempt()
    assert client.verifies[0].get("claimed_user_id") is None


def test_lecture_grant_holds_door_open_without_blocking(face_frame):
    client = FakeClient({**GRANT, "hold_seconds": 3000})
    n, lock = make(face_frame, client)
    out = n.attempt()
    assert out.result == "granted" and out.unlocked is True
    assert lock.holds == [3000.0] and lock.calls == []
    assert client.acks == [(41, True)]


def test_student_attendance_never_unlocks_or_acks(face_frame):
    client = FakeClient({"decision": "ATTENDANCE", "reason": "Attendance present for DSP", "event_id": 7})
    n, lock = make(face_frame, client)
    out = n.attempt()
    assert out.result == "attendance" and out.unlocked is False
    assert lock.calls == [] and getattr(lock, "holds", []) == [] and client.acks == []
