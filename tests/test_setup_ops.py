import zipfile

import pytest

from mdc import setup_ops as ops


def _payload(tmp_path, names):
    p = tmp_path / "payload.zip"
    with zipfile.ZipFile(p, "w", zipfile.ZIP_LZMA) as z:
        for n in names:
            z.writestr(n, b"x" * 1000)
    return p


def test_extract_reports_progress_and_files(tmp_path):
    p = _payload(tmp_path, ["DataChat.exe", "assets/fonts/a.ttf"])
    seen = []
    ops.extract(p, tmp_path / "out", lambda d, t, n: seen.append((d, t)))
    assert (tmp_path / "out" / "assets" / "fonts" / "a.ttf").exists()
    assert seen[-1] == (2000, 2000)


def test_extract_refuses_paths_outside_dest(tmp_path):
    p = _payload(tmp_path, ["../evil.txt"])
    with pytest.raises(ValueError):
        ops.extract(p, tmp_path / "out")


def test_cancel_stops_extract(tmp_path):
    p = _payload(tmp_path, ["a", "b"])
    with pytest.raises(ops.Cancelled):
        ops.extract(p, tmp_path / "out", cancelled=lambda: True)


def test_move_aside_keeps_old_until_new_is_in(tmp_path):
    dest = tmp_path / "Data Chat"
    dest.mkdir()
    (dest / "DataChat.exe").write_text("old")
    old = ops.move_aside(dest)
    assert not dest.exists() and (old / "DataChat.exe").read_text() == "old"
