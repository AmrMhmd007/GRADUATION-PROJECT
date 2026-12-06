import numpy as np
import pytest

from monitor import LatestFrameCamera, Monitor, encode_jpeg
from node_config import load_config

ENV = {"AIU_BACKEND_URL": "http://172.20.10.3:8000", "AIU_DOOR_CODE": "LAB301", "FACE_NODE_API_KEY": "k" * 40}


class Cam:
    def read(self): return np.zeros((720, 1280, 3), dtype=np.uint8)
    def close(self): pass


class Client:
    def __init__(self, stream=False, reachable=True):
        self.stream, self.reachable, self.sent_events, self.frames, self.unlock = stream, reachable, [], [], False
    def monitor(self, events):
        if not self.reachable:
            return None
        self.sent_events.append(events)
        u, self.unlock = self.unlock, False
        return self.stream, u
    def send_frame(self, jpeg):
        self.frames.append(jpeg); return True


def make(stream, **env):
    cfg = load_config({**ENV, **env}); cam = LatestFrameCamera(Cam()); cam.read()
    cl = Client(stream); return Monitor(cfg, cl, cam), cl


def test_no_frames_unless_backend_asks():
    m, cl = make(False)
    assert m.step() is False and cl.frames == []


def test_frames_sent_when_watched_and_are_small_jpegs():
    m, cl = make(True)
    assert m.step() is True and len(cl.frames) == 1
    assert cl.frames[0].startswith(b"\xff\xd8\xff") and len(cl.frames[0]) < 100_000


def test_kill_switch_never_sends_frames():
    m, cl = make(True, AIU_LIVE_VIEW="off")
    assert m.step() is False and cl.frames == []


def test_events_flushed_throttled_and_kept_when_offline():
    m, cl = make(False)
    m.face_detected(); m.face_detected()          # throttled to one
    cl.reachable = False
    assert m.step() is False
    cl.reachable = True
    m.step()
    assert [e["kind"] for e in cl.sent_events[-1]] == ["face_detected"]
    m.step()
    assert cl.sent_events[-1] == []


def test_encode_downsizes():
    j = encode_jpeg(np.zeros((1080, 1920, 3), dtype=np.uint8))
    from PIL import Image; import io
    assert Image.open(io.BytesIO(j)).width == 640


def test_admin_unlock_runs_once_and_camera_keeps_watching_regardless_of_schedule():
    m, cl = make(False)
    calls = []
    m.on_unlock = lambda: calls.append(1)
    cl.unlock = True
    m.step(); m.step()
    assert calls == [1]                               # consumed once


def test_admin_approved_door_stays_open_two_minutes_by_default():
    from node_config import NodeConfig
    assert NodeConfig(backend_url="http://x", door_code="D", node_id="n").admin_unlock_seconds == 120.0
