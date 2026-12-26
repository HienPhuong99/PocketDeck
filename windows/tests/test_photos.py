"""Tests for G2: read-only ADB photo & video sync (adb/photos.py and ui/photos_window.py)."""
from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from pocketdeck.adb.manager import AdbManager  # noqa: E402
from pocketdeck.adb.photos import (  # noqa: E402
    ALL,
    NEW,
    MediaItem,
    PhotoError,
    PhotoSyncIndex,
    clean_filename,
    copy_media,
    list_media,
    parse_media_stat_lines,
    target_path,
)
from pocketdeck.ui import PhotosDialog  # noqa: E402

GIT_SH = Path(r"C:\Program Files\Git\usr\bin\sh.exe")
SH = str(GIT_SH) if GIT_SH.is_file() else (shutil.which("sh") if os.name != "nt" else None)


def _pump_until(predicate, timeout: float = 4.0) -> bool:
    app = QApplication.instance()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    app.processEvents()
    return bool(predicate())


def test_clean_filename_and_parse_media_stat_lines() -> None:
    assert clean_filename('a<b>c:d/e\\f|g?h*i.jpg') == "e_f_g_h_i.jpg"
    assert clean_filename("CON.jpg") == "CON_.jpg"
    assert clean_filename("..") == "media_file"
    assert clean_filename("anh đẹp.JPG ") == "anh đẹp.JPG"

    raw = "\n".join(
        [
            "100|1730000100|/sdcard/DCIM/.thumbnails/thumb.jpg",
            "200|1730000200|/sdcard/DCIM/Camera/IMG_001.jpg",
            "500|1730000500|/sdcard/DCIM/Camera/VID_002.MP4",
            "50|1730000400|/sdcard/Pictures/note.txt",
            "300|1730000300|/sdcard/Pictures/.hidden/secret.png",
            "150|1730000600|/sdcard/Movies/clip.webm",
            "bad-line",
        ]
    )
    items = parse_media_stat_lines(raw)
    assert [i.name for i in items] == ["clip.webm", "VID_002.MP4", "IMG_001.jpg"]
    assert [i.is_video for i in items] == [True, True, False]


def test_target_path_and_sync_index(tmp_path: Path) -> None:
    dest = tmp_path / "photos"
    t = 1730000000.0  # Oct 2024
    item = MediaItem("/sdcard/DCIM/Camera/IMG_001.jpg", 5, t, "IMG_001.jpg", False)
    dst1, exists1 = target_path(dest, item)
    assert not exists1
    assert dst1.parent.name == item.taken.strftime("%Y-%m")

    # Same size and mtime within 2s -> considered already copied
    dst1.parent.mkdir(parents=True, exist_ok=True)
    dst1.write_bytes(b"12345")
    os.utime(dst1, (t + 1.0, t + 1.0))
    dst2, exists2 = target_path(dest, item)
    assert exists2 and dst2 == dst1

    # Different content -> numbered (2), original untouched
    item_diff = MediaItem("/sdcard/DCIM/Camera/IMG_001.jpg", 6, t, "IMG_001.jpg", False)
    dst3, exists3 = target_path(dest, item_diff)
    assert not exists3 and dst3.name == "IMG_001 (2).jpg"

    # PhotoSyncIndex persistence & corrupt file resilience
    idx_path = tmp_path / "index.json"
    idx_path.write_text("{corrupt json", encoding="utf-8")
    idx = PhotoSyncIndex(idx_path)
    assert not idx.is_recorded("SER1", item)
    idx.record("SER1", item, dst1)
    idx.save()

    idx2 = PhotoSyncIndex(idx_path)
    assert idx2.is_recorded("SER1", item)
    assert not idx2.is_recorded("SER2", item)


def test_copy_media_is_strictly_read_only_and_handles_errors(tmp_path: Path) -> None:
    commands: list[list[str]] = []
    t = 1730000200.0
    items = [
        MediaItem("/sdcard/DCIM/Camera/ok1.jpg", 4, t, "ok1.jpg", False),
        MediaItem("/sdcard/DCIM/Camera/fail.jpg", 4, t - 10, "fail.jpg", False),
        MediaItem("/sdcard/DCIM/Camera/ok2.mp4", 6, t - 20, "ok2.mp4", True),
    ]

    class MockAdb(AdbManager):
        def __init__(self) -> None:
            self.adb_path = Path(__file__)
            self.scrcpy_server_path = None

        def run(self, args, serial=None, timeout=15.0, check=True):
            commands.append(list(args))
            if args[0] == "pull":
                src, dst = args[1], Path(args[2])
                if src.endswith("fail.jpg"):
                    dst.write_bytes(b"pa")  # half-written part file must be cleaned up
                    raise RuntimeError("read error")
                payload = b"data" if src.endswith("ok1.jpg") else b"video1"
                dst.write_bytes(payload)
            return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")

    adb = MockAdb()
    dest = tmp_path / "out"
    index = PhotoSyncIndex(tmp_path / "idx.json")

    res = copy_media(adb, "S1", items, dest, index=index, keep_free=0)
    assert len(res.copied) == 2
    assert res.missed == 1 and res.skipped == 0 and not res.stopped
    # Ensure no .part file left behind
    assert list(dest.rglob("*.part")) == []
    # Check preserved mtime
    saved_ok1 = next(p for p in res.copied if p.name == "ok1.jpg")
    assert abs(saved_ok1.stat().st_mtime - t) <= 2.0
    # Strictly read-only on device
    for cmd in commands:
        assert cmd[0] == "pull"
        joined = " ".join(cmd).lower()
        assert "rm " not in joined and "mv " not in joined and "push" not in joined

    # Re-running skips already-present files
    commands.clear()
    res2 = copy_media(adb, "S1", [items[0], items[2]], dest, index=index, keep_free=0)
    assert res2.copied == [] and res2.skipped == 2 and commands == []

    # Stopping early stops cleanly
    res_stop = copy_media(adb, "S1", items, dest, stopped=lambda: True, keep_free=0)
    assert res_stop.stopped and res_stop.copied == []

    # Insufficient disk space check
    with pytest.raises(PhotoError):
        copy_media(adb, "S1", items, dest, keep_free=10**15)


@pytest.mark.skipif(SH is None, reason="needs a POSIX shell")
def test_list_media_read_only_shell_scan(tmp_path: Path) -> None:
    dcim = tmp_path / "DCIM" / "Camera"
    thumbs = tmp_path / "DCIM" / ".thumbnails"
    dcim.mkdir(parents=True)
    thumbs.mkdir(parents=True)
    (dcim / "photo.jpg").write_bytes(b"123")
    (thumbs / "ignore.jpg").write_bytes(b"999")
    (dcim / "note.txt").write_text("hi", encoding="utf-8")

    class ShellAdb(AdbManager):
        def __init__(self) -> None:
            self.adb_path = Path(__file__)
            self.scrcpy_server_path = None

        def run(self, args, serial=None, timeout=15.0, check=True):
            assert args[0] == "shell"
            env = {**os.environ, "PATH": f"{Path(SH).parent}{os.pathsep}{os.environ['PATH']}"}
            return subprocess.run([SH, "-c", args[1]], capture_output=True, env=env)

    found = list_media(ShellAdb(), "S1", roots=(tmp_path.joinpath("DCIM").as_posix(),))
    assert [i.name for i in found] == ["photo.jpg"]


def test_photos_dialog_filters_and_remembers_copied(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication(["PocketDeckTests"])
    phone_dir = tmp_path / "phone"
    phone_dir.mkdir()
    p1 = phone_dir / "IMG_1.jpg"
    p2 = phone_dir / "IMG_2.jpg"
    p1.write_bytes(b"aaaa")
    p2.write_bytes(b"bbbb")
    t1 = time.time() - 60
    t2 = time.time() - 3600 * 24 * 10
    stat_out = f"4|{int(t1)}|{p1.as_posix()}\n4|{int(t2)}|{p2.as_posix()}\n"

    class MockAdb(AdbManager):
        def __init__(self) -> None:
            self.adb_path = Path(__file__)
            self.scrcpy_server_path = None

        def run(self, args, serial=None, timeout=15.0, check=True):
            if args[0] == "shell":
                return SimpleNamespace(returncode=0, stdout=stat_out.encode("utf-8"), stderr=b"")
            if args[0] == "pull":
                shutil.copyfile(args[1], args[2])
            return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")

    dest = tmp_path / "pc_photos"
    index_path = tmp_path / "copied_photos.json"
    saved_events: list[int] = []
    dlg = PhotosDialog(
        parent=None,
        adb=MockAdb(),
        serial="SER1",
        dest_folder=dest,
        index_path=index_path,
        on_saved=lambda _folder, n: saved_events.append(n),
    )
    assert _pump_until(lambda: len(dlg.items) == 2)
    assert dlg.period.currentData() == NEW
    assert len(dlg.selected_items()) == 2

    dlg._on_go_clicked()
    assert _pump_until(lambda: not dlg._copying and saved_events == [2])
    # After copying, NEW filter selects 0 items
    assert len(dlg.selected_items()) == 0

    # Delete files on PC to verify PhotoSyncIndex still remembers them
    shutil.rmtree(dest)
    dlg2 = PhotosDialog(
        parent=None,
        adb=MockAdb(),
        serial="SER1",
        dest_folder=dest,
        index_path=index_path,
    )
    assert _pump_until(lambda: len(dlg2.items) == 2)
    assert len(dlg2.selected_items()) == 0  # remembered by index
    dlg2.period.setCurrentIndex(dlg2.period.findData(ALL))
    dlg2.apply_filter()
    assert len(dlg2.selected_items()) == 2
    dlg.close()
    dlg2.close()
    app.processEvents()
