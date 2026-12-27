"""Touch mapping, session switching, tray, recording and ADB transfers must never hit the wrong target or lose data."""
from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import av  # noqa: E402
import numpy as np  # noqa: E402
import pytest  # noqa: E402
from PySide6.QtCore import QEvent, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QCloseEvent, QImage, QKeyEvent, QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from pocketdeck.adb.adb_fs import AdbFileSystem, AdbTransferEngine  # noqa: E402
from pocketdeck.adb.manager import AdbManager  # noqa: E402
from pocketdeck.adb.stream import ScrcpyControlSerializer  # noqa: E402
from pocketdeck.config import Settings  # noqa: E402
from pocketdeck.media.record import Recorder  # noqa: E402
from pocketdeck.protocol.file_transfer import DirListing, FsEntry, LocalFileSystem  # noqa: E402
from pocketdeck.protocol.session import connect_decklink  # noqa: E402
from pocketdeck.ui import PhoneWindow, phone_window  # noqa: E402
from pocketdeck.ui.file_window import _FsPaneWidget  # noqa: E402
from tools.fake_android import FakeAndroidDevice  # noqa: E402

GIT_SH = Path(r"C:\Program Files\Git\usr\bin\sh.exe")
SH = str(GIT_SH) if GIT_SH.is_file() else (shutil.which("sh") if os.name != "nt" else None)


def _pump_until(predicate, timeout: float = 6.0) -> bool:
    app = QApplication.instance()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.02)
    return bool(predicate())


@pytest.fixture
def win(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(QMessageBox, "warning", lambda *_a: None)  # modal: it would wait for a click forever
    app = QApplication.instance() or QApplication(["PocketDeckTests"])
    settings = Settings(path=tmp_path / "settings.json", local_mode=True)
    settings["port"] = 0
    settings["download_dir"] = str(tmp_path / "downloads")
    w = PhoneWindow(settings=settings, open_audio_device=False, enable_tray=False)
    w.phones = []
    w.show()
    app.processEvents()
    yield w
    app.setQuitOnLastWindowClosed(True)
    w._quit_app()
    app.processEvents()


def _phone(win: PhoneWindow, name: str):
    """A phone that connects to this PC."""
    coro = connect_decklink(
        "127.0.0.1", win.backend.host_port, win.settings.active_password(), client_id="1", client_name=name, platform="android"
    )
    session = win.backend.submit(coro).result(timeout=8)
    win.phones.append(session)  # keep it alive: a collected session drops the connection
    return session


# ---------------------------------------------------------------- Touch
def test_fullscreen_touch_lands_where_the_picture_is(win: PhoneWindow) -> None:
    touches: list[tuple[str, float, float]] = []
    win.backend.send_touch = lambda act, nx, ny, *_: touches.append((act, nx, ny))
    win._qimage = QImage(360, 800, QImage.Format.Format_ARGB32)
    win.src_size = (360, 800)
    win.fullscreen = True
    win.resize(1600, 800)  # the 360 px wide picture is drawn from x=620 to x=980

    def press(x: float, y: float) -> None:
        for kind, buttons in ((QEvent.Type.MouseButtonPress, Qt.MouseButton.LeftButton), (QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton)):
            pos = QPointF(x, y)
            ev = QMouseEvent(kind, pos, pos, Qt.MouseButton.LeftButton, buttons, Qt.KeyboardModifier.NoModifier)
            (win.mousePressEvent if kind == QEvent.Type.MouseButtonPress else win.mouseReleaseEvent)(ev)

    press(710, 200)
    assert touches[0] == ("touch_down", pytest.approx(0.25, abs=0.01), pytest.approx(0.25, abs=0.01))
    touches.clear()
    press(100, 200)  # black bar beside the picture
    assert touches == []


# ---------------------------------------------------------------- Sessions
def test_second_phone_never_mixes_into_the_first(win: PhoneWindow) -> None:
    got: list[bytes] = []
    win.backend.decoder.submit = lambda data, is_config=False: got.append(data)
    first, second = _phone(win, "A"), _phone(win, "B")
    assert _pump_until(lambda: len(win.backend.host_server.sessions) == 2)
    win.backend.submit(second.send_video(0, 0, 360, 800, b"from-B")).result(5)
    win.backend.submit(second.send_clipboard("clip-B")).result(5)
    win.backend.submit(first.send_video(0, 0, 360, 800, b"from-A")).result(5)
    assert _pump_until(lambda: b"from-A" in got)
    _pump_until(lambda: b"from-B" in got, timeout=0.5)
    assert got == [b"from-A"]
    assert win.backend.active_label == "A"
    assert QApplication.clipboard().text() != "clip-B"


def test_disconnecting_clears_the_picture(win: PhoneWindow) -> None:
    _phone(win, "A")
    assert _pump_until(lambda: win.backend.active_mode == "decklink")
    win._on_video_frame(np.zeros((80, 36, 4), np.uint8), 36, 80)
    assert win._qimage is not None
    win.backend.submit(win.backend.disconnect_active()).result(5)
    assert _pump_until(lambda: win._qimage is None, timeout=2)
    win._on_video_frame(np.zeros((80, 36, 4), np.uint8), 36, 80)  # a frame that was still being decoded
    assert win._qimage is None


def test_file_window_follows_the_current_session(win: PhoneWindow) -> None:
    _phone(win, "A")
    assert _pump_until(lambda: win.backend.active_label == "A")
    win.open_file_transfer_window()
    old = win.file_win
    win.backend.submit(win.backend.disconnect_active()).result(5)
    _phone(win, "B")
    assert _pump_until(lambda: win.backend.active_label == "B")
    win.open_file_transfer_window()
    assert win.file_win is not old and win.file_win.peer_label == "B"
    assert not old.isVisible()


def test_failed_mirroring_leaves_no_scrcpy_behind(win: PhoneWindow, monkeypatch) -> None:
    made = []

    class BrokenScrcpy:
        def __init__(self, **kw) -> None:
            self.on_disconnected, self.closed = kw["on_disconnected"], False
            made.append(self)

        async def start(self) -> None:
            raise TimeoutError("no video")

        async def close(self, reason: str = "closed") -> None:
            self.closed = True
            if self.on_disconnected:
                self.on_disconnected(reason)

    monkeypatch.setattr(phone_window, "ScrcpySession", BrokenScrcpy)
    win.open_file_transfer_window = lambda: None
    win.backend.adb.scrcpy_server_path = Path(__file__)
    win.backend.submit(win.backend.connect_adb_async("SERIAL")).result(5)
    assert made[0].closed
    assert win.backend.active_mode == "adb" and win.backend.adb_xfer is not None  # files still work


def test_closing_to_tray_keeps_the_host_running(win: PhoneWindow) -> None:
    QApplication.instance().setQuitOnLastWindowClosed(False)  # what --tray does
    win.tray = SimpleNamespace(hide=lambda: None)
    ev = QCloseEvent()
    win.closeEvent(ev)
    assert not ev.isAccepted() and win.isHidden()
    assert win.backend.loop.is_running()


# ---------------------------------------------------------------- File window
def test_file_pane_ignores_late_answers_and_odd_dates(win: PhoneWindow) -> None:
    class SlowFs(LocalFileSystem):
        async def list_dir(self, path: str) -> DirListing:
            await asyncio.sleep(0.4 if path == "slow" else 0.0)
            return DirListing(path=path, parent=None, entries=[FsEntry("a.txt", "a.txt", False, 1, 1e15)], free_bytes=0)

    pane = _FsPaneWidget("t", SlowFs(), win.backend.submit)
    pane.navigate("slow")
    pane.navigate("fast")
    assert _pump_until(lambda: pane.current_path == "fast")
    _pump_until(lambda: pane.current_path == "slow", timeout=0.7)
    assert pane.current_path == "fast"
    assert pane.table.item(0, 2) is not None and pane.table.item(0, 2).text() == "—"


def test_message_that_cannot_be_sent_is_reported(win: PhoneWindow) -> None:
    _phone(win, "A")
    assert _pump_until(lambda: win.backend.active_label == "A")
    win.open_file_transfer_window()
    fwin = win.file_win
    win.backend.submit(win.backend.decklink_session.close()).result(5)
    fwin.chat_input.setText("xin chào")
    fwin.send_chat_message()
    assert _pump_until(lambda: "Không gửi được" in fwin.chat_log.toPlainText(), timeout=2)


# ---------------------------------------------------------------- Recording
def test_recording_a_still_screen_keeps_its_length_and_older_files(tmp_path: Path) -> None:
    def record() -> Path:
        rec = Recorder(tmp_path, prefix="P", audio=False, stamp="same-second")
        rec.video(av.VideoFrame.from_ndarray(np.zeros((64, 32, 3), np.uint8), format="rgb24"))
        time.sleep(0.8)  # nothing moves on the phone, so it sends no frame
        return rec.stop()[0]

    first = record()
    with av.open(str(first)) as c:
        last = [float(f.pts * f.time_base) for f in c.decode(video=0)][-1]
    assert last >= 0.7
    assert record() != first and first.is_file()


# ---------------------------------------------------------------- ADB files
class _FolderAdb(AdbManager):
    """Runs the real shell scripts on a local folder instead of a phone."""

    def __init__(self) -> None:
        self.adb_path = self.scrcpy_server_path = Path(__file__)
        self.timeouts: list[float] = []

    def run(self, args, serial=None, timeout=15.0, check=True):
        if args[0] in ("push", "pull"):
            self.timeouts.append(timeout)
            shutil.copyfile(args[1], args[2])
        elif args[0] == "shell" and len(args) == 2:
            env = {**os.environ, "PATH": f"{Path(SH).parent}{os.pathsep}{os.environ['PATH']}"}
            p = subprocess.run([SH, "-c", args[1]], capture_output=True, env=env)
            if check and p.returncode:
                raise RuntimeError(p.stderr.decode("utf-8", "replace").strip() or "failed")
            return p
        return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")


@pytest.mark.skipif(SH is None, reason="needs a POSIX shell")
def test_adb_never_overwrites_another_file(tmp_path: Path) -> None:
    phone, pc = tmp_path / "phone", tmp_path / "pc"
    phone.mkdir()
    pc.mkdir()
    (phone / "ảnh 1.jpg").write_text("phone")
    (phone / "b.jpg").write_text("other")
    (pc / "ảnh 1.jpg").write_text("pc")
    adb = _FolderAdb()
    fs, xfer = AdbFileSystem(adb, "S"), AdbTransferEngine(adb, "S")

    async def _run() -> None:
        pulled = (await xfer.pull_items([(phone / "ảnh 1.jpg").as_posix()], pc))[0]
        assert pulled.status == "completed", pulled.error
        assert {p.name: p.read_text() for p in pc.iterdir()} == {"ảnh 1.jpg": "pc", "ảnh 1 (2).jpg": "phone"}

        sent = (await xfer.send_items([pc / "ảnh 1.jpg"], phone.as_posix()))[0]
        assert sent.status == "completed", sent.error
        assert (phone / "ảnh 1.jpg").read_text() == "phone"
        assert Path(sent.saved_path).name == "ảnh 1 (2).jpg" and Path(sent.saved_path).read_text() == "pc"

        with pytest.raises(RuntimeError):
            await fs.rename((phone / "ảnh 1.jpg").as_posix(), "b.jpg")
        assert (phone / "b.jpg").read_text() == "other" and (phone / "ảnh 1.jpg").is_file()
        await fs.rename((phone / "b.jpg").as_posix(), "c.jpg")
        assert (phone / "c.jpg").read_text() == "other"

    asyncio.run(_run())
    assert min(adb.timeouts) >= 3600  # a long video over Wi-Fi takes more than five minutes


def test_keys_and_mouse_buttons_reach_the_phone(win) -> None:
    sent: list[tuple[str, bool, bool]] = []
    win.backend.send_nav = lambda name, shift=False, ctrl=False: sent.append((name, shift, ctrl))
    win.backend.active_mode = "adb"
    win._qimage = QImage(108, 240, QImage.Format.Format_ARGB32)

    def press(key, mods=Qt.KeyboardModifier.NoModifier) -> None:
        win.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, key, mods))

    press(Qt.Key.Key_Left, Qt.KeyboardModifier.ShiftModifier)
    press(Qt.Key.Key_Delete)
    press(Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    pos = win._image_rect().center()
    for button in (Qt.MouseButton.RightButton, Qt.MouseButton.MiddleButton):
        win.mousePressEvent(
            QMouseEvent(QEvent.Type.MouseButtonPress, pos, win.mapToGlobal(pos), button, button, Qt.KeyboardModifier.NoModifier)
        )
    win.backend.active_mode = ""
    assert sent == [
        ("left", True, False),
        ("delete", False, False),
        ("select_all", False, False),
        ("back", False, False),
        ("home", False, False),
    ]


def test_named_keys_carry_shift_and_ctrl() -> None:
    raw = ScrcpyControlSerializer.press_named_key("left", shift=True)
    assert len(raw) == 28 and raw[2:6] == (21).to_bytes(4, "big") and raw[10:14] == (0x41).to_bytes(4, "big")
    assert ScrcpyControlSerializer.press_named_key("copy")[10:14] == (0x3000).to_bytes(4, "big")
    assert ScrcpyControlSerializer.press_named_key("không có") == b""


def test_ctrl_drag_is_two_fingers_about_the_centre(win) -> None:
    sent = []
    win.backend.send_touch = lambda act, nx, ny, w, h, finger=None: sent.append((act, round(nx, 2), round(ny, 2), finger))
    win._qimage = QImage(108, 240, QImage.Format.Format_ARGB32)
    ir = win._image_rect()
    left, none, ctrl = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.ControlModifier

    def mouse(kind, handler, fy, buttons) -> None:
        pos = QPointF(ir.center().x(), ir.top() + ir.height() * fy)
        handler(QMouseEvent(kind, pos, win.mapToGlobal(pos), left, buttons, ctrl))

    mouse(QEvent.Type.MouseButtonPress, win.mousePressEvent, 0.4, left)
    mouse(QEvent.Type.MouseMove, win.mouseMoveEvent, 0.2, left)
    mouse(QEvent.Type.MouseButtonRelease, win.mouseReleaseEvent, 0.2, none)
    assert sent == [
        ("touch_down", 0.5, 0.4, 0), ("touch_down", 0.5, 0.6, 1),
        ("touch_move", 0.5, 0.2, 0), ("touch_move", 0.5, 0.8, 1),
        ("touch_up", 0.5, 0.2, 0), ("touch_up", 0.5, 0.8, 1),
    ]


def test_dropped_phone_is_called_back_but_not_after_it_hangs_up(win, monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(phone_window, "RECONNECT_DELAYS", (0.1, 0.1, 0.1, 0.3, 0.3, 0.3))
    backend = win.backend

    def on_loop(coro):
        return backend.submit(coro).result(timeout=10)

    def phone(port: int = 0) -> FakeAndroidDevice:
        return FakeAndroidDevice(password="654321", port=port, width=180, height=390, storage_dir=tmp_path / "phone")

    first = phone()
    port = on_loop(first.start())
    on_loop(backend.connect_decklink_async(f"127.0.0.1:{port}", "654321"))
    assert backend.active_mode == "decklink"
    on_loop(first.stop())
    assert _pump_until(lambda: backend.active_mode == "")

    second = phone(port)
    on_loop(second.start())
    assert _pump_until(lambda: backend.active_mode == "decklink"), "did not reconnect"

    session = next(iter(second.server.sessions))
    on_loop(session.send_control("bye"))
    assert _pump_until(lambda: backend.active_mode == "")
    assert not _pump_until(lambda: backend.active_mode == "decklink", timeout=1.5), "called back after a hang-up"
    on_loop(second.stop())
