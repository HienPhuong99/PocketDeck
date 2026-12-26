"""Tests for G4: scrcpy virtual display (new_display) and camera viewer (video_source=camera)."""
from __future__ import annotations

import asyncio
import os
import struct
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from pocketdeck.adb.apps import AndroidApp  # noqa: E402
from pocketdeck.adb.manager import AdbManager  # noqa: E402
from pocketdeck.adb.stream import (  # noqa: E402
    CODEC_ID_H264,
    SC_START_APP,
    ScrcpyControlSerializer,
    ScrcpySession,
    build_scrcpy_server_args,
)
from pocketdeck.ui import ExtraDisplayWindow, VirtualDisplayDialog  # noqa: E402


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


def test_start_app_packet_and_server_args_validation() -> None:
    pkt = ScrcpyControlSerializer.start_app("com.android.settings")
    assert pkt[0] == SC_START_APP
    assert pkt[1] == len(b"com.android.settings")
    assert pkt[2:] == b"com.android.settings"
    assert ScrcpyControlSerializer.start_app("  ") == b""
    long_pkt = ScrcpyControlSerializer.start_app("a" * 300)
    assert long_pkt[1] == 255 and len(long_pkt) == 257

    # Default display args
    d_args = build_scrcpy_server_args("5.0.1", 0x1234, max_size=1280, max_fps=30, bitrate_bps=4_000_000)
    assert "control=true" in d_args and "audio=true" in d_args
    assert not any(a.startswith("new_display=") for a in d_args)

    # Virtual display args
    v_args = build_scrcpy_server_args(
        "5.0.1", 0x1234, video_source="display", new_display="1080x1920/320"
    )
    assert "new_display=1080x1920/320" in v_args
    assert "control=true" in v_args

    # Camera args force control=false and audio=false
    c_args = build_scrcpy_server_args(
        "5.0.1", 0x1234, enable_audio=True, enable_control=True,
        video_source="camera", camera_facing="front", camera_size="1280x720"
    )
    assert "video_source=camera" in c_args
    assert "camera_facing=front" in c_args
    assert "camera_size=1280x720" in c_args
    assert "control=false" in c_args and "audio=false" in c_args

    # Validation rejects invalid / injected values
    with pytest.raises(ValueError):
        build_scrcpy_server_args("5.0.1", 1, video_source="screen;id")
    with pytest.raises(ValueError):
        build_scrcpy_server_args("5.0.1", 1, new_display="1080x1920;rm -rf /")
    with pytest.raises(ValueError):
        build_scrcpy_server_args("5.0.1", 1, camera_facing="side")
    with pytest.raises(ValueError):
        build_scrcpy_server_args("5.0.1", 1, camera_size="bad")


def test_scrcpy_session_camera_skips_control_and_vd_sends_start_app(monkeypatch) -> None:
    class MockAdb(AdbManager):
        def __init__(self) -> None:
            self.adb_path = Path(__file__)
            self.scrcpy_server_path = Path(__file__)

        def run(self, args, serial=None, timeout=15.0, check=True):
            return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")

    class FakeProc:
        stdout = None

        def poll(self):
            return None

        def terminate(self):
            pass

    monkeypatch.setattr("pocketdeck.adb.stream.subprocess.Popen", lambda *_a, **_kw: FakeProc())

    async def _run_case(mode: str) -> tuple[int, bytes]:
        conns = 0
        ctrl_bytes = bytearray()
        ctrl_received = asyncio.Event()

        async def _handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
            nonlocal conns
            conns += 1
            idx = conns
            if idx == 1:
                # Video socket: dummy byte + 64-byte name + codec id
                writer.write(b"\x00" + b"MockPhone".ljust(64, b"\x00") + struct.pack(">I", CODEC_ID_H264))
                await writer.drain()
                await asyncio.sleep(0.25)
            elif idx == 2 and mode == "vd":
                data = await asyncio.wait_for(reader.read(256), timeout=2.0)
                ctrl_bytes.extend(data)
                ctrl_received.set()
                await asyncio.sleep(0.1)
            writer.close()

        srv = await asyncio.start_server(_handler, "127.0.0.1", 0)
        port = srv.sockets[0].getsockname()[1]
        monkeypatch.setattr("pocketdeck.adb.stream._pick_free_tcp_port", lambda: port)

        try:
            sess = ScrcpySession(
                adb=MockAdb(),
                serial="S1",
                enable_audio=False,
                enable_control=(mode == "vd"),
                video_source="camera" if mode == "camera" else "display",
                new_display="720x1280/240" if mode == "vd" else None,
                start_app="com.android.settings" if mode == "vd" else "",
                camera_facing="back" if mode == "camera" else "",
            )
            await sess.start()
            if mode == "vd":
                await asyncio.wait_for(ctrl_received.wait(), timeout=2.0)
            else:
                await asyncio.sleep(0.1)
            await sess.close("test_done")
            return conns, bytes(ctrl_bytes)
        finally:
            srv.close()
            await srv.wait_closed()

    async def _run_all() -> None:
        cam_conns, cam_ctrl = await _run_case("camera")
        assert cam_conns == 1 and cam_ctrl == b""

        vd_conns, vd_ctrl = await _run_case("vd")
        assert vd_conns == 2
        assert vd_ctrl == ScrcpyControlSerializer.start_app("com.android.settings")

    asyncio.run(_run_all())


def test_virtual_display_dialog_and_extra_window(monkeypatch) -> None:
    app = QApplication.instance() or QApplication(["PocketDeckTests"])
    launched: list[tuple[str, str, str]] = []
    apps = [
        AndroidApp("com.android.settings", "Settings", "Cài đặt", "com.android.settings/.Settings"),
        AndroidApp("com.miui.calculator", "Calculator", "Máy tính", "com.miui.calculator/.Calc"),
    ]
    dlg = VirtualDisplayDialog(
        parent=None,
        load_apps_fn=lambda: apps,
        on_launch=lambda pkg, lbl, spec: launched.append((pkg, lbl, spec)),
    )
    assert _pump_until(lambda: len(dlg.apps) == 2)
    dlg.search.setText("may tinh")
    assert dlg.list.count() == 2  # blank + calculator
    dlg.list.setCurrentRow(1)
    dlg.preset.setCurrentIndex(1)  # 1280x720/240
    dlg._accept_selected()
    assert launched == [("com.miui.calculator", "Calculator", "1280x720/240")]

    # ExtraDisplayWindow receives frames and closes cleanly without launching real adb
    closed_calls = []

    class DummySession:
        def __init__(self, **kw) -> None:
            self.on_disconnected = kw.get("on_disconnected")

        async def start(self) -> None:
            return None

        async def close(self, reason: str = "closed") -> None:
            closed_calls.append(reason)

    monkeypatch.setattr("pocketdeck.ui.extra_display.ScrcpySession", DummySession)

    def _run_sync(coro):
        asyncio.run(coro)

    win = ExtraDisplayWindow(
        adb=AdbManager(),
        serial="S1",
        submit_coro=_run_sync,
        mode="camera",
        title="Camera test",
        camera_facing="back",
    )
    win._on_frame(np.zeros((120, 160, 4), dtype=np.uint8), 160, 120)
    assert win.canvas._qimage is not None
    win.close()
    app.processEvents()
    assert "window_closed" in closed_calls
