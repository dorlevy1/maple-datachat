import numpy as np

from mdc.wgc import WindowSource


def test_crop_maps_screen_to_window_frame():
    s = WindowSource()
    buf = np.zeros((1080 + 31, 1920, 4), np.uint8)      # window frame with a 31 px title bar
    buf[31 + 100, 200] = (1, 2, 3, 255)
    s._buf, s._geom = buf, (1920, 31, 0, 31)             # client at screen x=1920 (2nd monitor)
    px = s.crop(1920 + 200, 31 + 100, 1, 1)
    assert px.shape == (1, 1, 3) and tuple(px[0, 0]) == (1, 2, 3)
    assert s.crop(1920 + 1900, 31 + 1070, 50, 50) is None  # runs off the window: caller falls back
