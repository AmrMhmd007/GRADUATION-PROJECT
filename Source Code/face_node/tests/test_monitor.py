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
        self.stream, self.reachable, self.sent_events, self.frames = stream, reachable, [], []
    def monitor(self, events):
        if not self.reachable:
            return None
        self.sent_events.append(events)
        return self.stream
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


def test_node_idles_when_not_armed_and_arms_on_backend_say_so():
    import threading
    from face_door_node import FaceDoorNode

    class FakeCam(Cam):
        reads = 0
        def read(self): FakeCam.reads += 1; return super().read()

    class FakeClient(Client):
        def __init__(self): super().__init__(); self.armed = False
        def schedule(self): return (self.armed, "test")
        def report_node_fault(self, s): pass

    cl = FakeClient()
    node = FaceDoorNode(load_config(ENV), FakeCam(), None, cl)
    called = []
    node.face_present = lambda: called.append(1) or False
    stop = threading.Event()
    node.refresh_schedule(); assert node.armed is False
    t = threading.Thread(target=node.run, args=(stop,)); t.start()
    stop.wait(1.5); assert called == []              # idle: no face detection at all
    cl.armed = True; node.refresh_schedule(); stop.wait(0.8)
    stop.set(); t.join(3)
    assert called                                     # armed: detection runs
    node.refresh_schedule()
