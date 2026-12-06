from pathlib import Path

import cv2
import numpy as np

from mdc.channel_dialog import ChannelWatcher, find_selected_tile, parse_tile

DATA = Path(__file__).parent / "data"


def test_finds_highlighted_tile_in_a_game_frame():
    dlg = cv2.imread(str(DATA / "change_channel.png"))
    frame = np.full((1080, 1920, 3), (60, 90, 120), np.uint8)
    frame[400:400 + dlg.shape[0], 500:500 + dlg.shape[1]] = dlg
    x, y, w, h = find_selected_tile(frame)
    assert 1000 <= x <= 1030 and 550 <= y <= 570 and 85 <= w <= 100


def test_no_dialog_no_tile():
    frame = np.full((1080, 1920, 3), (60, 90, 120), np.uint8)
    cv2.rectangle(frame, (300, 300), (400, 330), (221, 170, 54), -1)   # a lone blue button
    assert find_selected_tile(frame) is None


def test_parse_tile_text():
    assert parse_tile("CH.22") == 22
    assert parse_tile("CH. 7") == 7
    assert parse_tile("CH.l5") == 15
    assert parse_tile("hello") is None


def test_watcher_applies_on_open_and_after_switch_fade():
    w = ChannelWatcher()
    assert w.feed(22, True, False, 0) is None          # first read: wait for a second one
    assert w.feed(22, True, False, 1) == 22            # opened: you're on 22
    assert w.feed(5, True, False, 2) is None           # picked 5
    assert w.feed(5, True, False, 3) is None
    assert w.feed(None, False, False, 4) is None
    assert w.feed(None, False, False, 5) is None       # closed
    assert w.feed(None, False, True, 6) == 5           # screen faded: switched to 5


def test_watcher_ignores_cancel():
    w = ChannelWatcher()
    w.feed(22, True, False, 0)
    w.feed(22, True, False, 1)
    w.feed(5, True, False, 2)
    w.feed(5, True, False, 3)
    w.feed(None, False, False, 4)
    w.feed(None, False, False, 5)
    assert w.feed(None, False, False, 30) is None      # no fade within 15 s: cancelled
    assert w.feed(None, False, True, 31) is None
