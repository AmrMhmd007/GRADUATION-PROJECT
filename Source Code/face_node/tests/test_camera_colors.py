import numpy as np

from camera import bgr_to_rgb


def test_picamera2_bgr_frames_become_rgb():
    bgr = np.zeros((2, 2, 4), dtype=np.uint8)        # 4 channels: B, G, R, padding
    bgr[..., 0], bgr[..., 1], bgr[..., 2] = 10, 20, 200   # a reddish pixel stored as B=10 G=20 R=200
    rgb = bgr_to_rgb(bgr)
    assert rgb.shape == (2, 2, 3) and rgb.flags["C_CONTIGUOUS"]
    assert tuple(rgb[0, 0]) == (200, 20, 10)          # R first now
