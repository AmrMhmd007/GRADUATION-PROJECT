import numpy as np

from liveness import BlinkLiveness


class Rect:
    def left(self): return 100
    def right(self): return 200
    def top(self): return 100
    def bottom(self): return 200
    def width(self): return 100


class FakeCore:
    def __init__(self):
        self.detections = 0
        self.shape_calls = 0

    def detect_faces(self, f):
        self.detections += 1
        return [(Rect(), 1.0)]

    def _load(self):
        def shape68(frame, rect):
            self.shape_calls += 1
            class P:  # noqa
                def __init__(s, x, y): s.x, s.y = x, y
            class S:
                def parts(s2):
                    # eye width 10; height set by the closure below
                    h = FakeCore.height
                    pts = [P(0, 0)] * 68
                    for base in (36, 42):
                        e = [P(0, 0), P(3, -h), P(7, -h), P(10, 0), P(7, h), P(3, h)]
                        pts[base:base + 6] = e
                    return pts
            return S()
        return {"shape68": shape68}


def test_detects_every_fourth_frame_but_samples_every_frame_for_blinks():
    core = FakeCore()
    lv = BlinkLiveness(core)
    frame = np.zeros((10, 10, 3), dtype=np.uint8)
    for i in range(24):
        FakeCore.height = 0.3 if 10 <= i <= 12 else 1.5       # eyes close for 3 frames
        lv.add(frame)
    assert core.detections == 6 and core.shape_calls == 24      # detector 1/4 of the time, landmarks on every frame
    assert lv.passed() is True
