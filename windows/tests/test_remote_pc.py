"""Tests for G6: opt-in PC remote screen streaming (CH_VIDEO) and control (CH_CONTROL) with consent & banner."""
from __future__ import annotations

import asyncio
import os
import time
from pathlib import Path

import av
import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from pocketdeck.config import Settings  # noqa: E402
from pocketdeck.protocol.framing import VIDEO_KIND_CONFIG, VIDEO_KIND_DATA  # noqa: E402
from pocketdeck.protocol.session import SessionCallbacks, connect_decklink  # noqa: E402
from pocketdeck.remote_pc import (  # noqa: E402
    PcInputController,
    PcScreenStreamer,
    extract_annexb_sps_pps,
)
from pocketdeck.ui import PhoneWindow  # noqa: E402


def _pump_until(predicate, timeout: float = 6.0) -> bool:
    app = QApplication.instance()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.02)
    app.processEvents()
    return bool(predicate())


def test_pc_input_controller_safety_and_release() -> None:
    sent: list[dict] = []
    ctrl = PcInputController(
        rect_fn=lambda: (0, 0, 1920, 1080),
        metrics_fn=lambda idx: {0: 1920, 1: 1080, 76: 0, 77: 0, 78: 1920, 79: 1080}.get(idx, 0),
        send_fn=lambda batch: sent.extend(batch),
    )

    assert ctrl.handle_control_message({"action": "touch_down", "nx": 0.5, "ny": 0.5}) is True
    assert ctrl.handle_control_message({"action": "touch_move", "nx": 0.25, "ny": 0.25}) is True
    assert ctrl.handle_control_message({"action": "scroll", "nx": 0.5, "ny": 0.5, "vscroll": -2.0}) is True
    assert ctrl.handle_control_message({"action": "text", "text": "Xin chào!"}) is True
    assert ctrl.handle_control_message({"action": "key", "key": "back"}) is True
    assert ctrl.handle_control_message({"action": "key", "key": "home"}) is True
    assert ctrl.handle_control_message({"action": "key", "key": "recents"}) is True

    # Blocked / malformed inputs
    assert ctrl.handle_control_message({"action": "key", "key": "win+l"}) is False
    assert ctrl.handle_control_message({"action": "key", "key": "ctrl+alt+del"}) is False
    assert ctrl.handle_control_message({"action": "touch_down", "nx": float("nan"), "ny": 0.5}) is False

    # Left button is still down -> release_all must emit LEFTUP
    before = len(sent)
    ctrl.release_all()
    assert len(sent) == before + 1
    assert sent[-1]["kind"] == "mouse" and sent[-1]["flags"] == 0x0004


def test_pc_screen_streamer_emits_decodable_h264_and_config() -> None:
    emitted: list[tuple[int, int, int, int, bytes]] = []
    tick = [0]

    def _grab() -> np.ndarray:
        tick[0] += 1
        arr = np.zeros((180, 320, 3), dtype=np.uint8)
        arr[:, :, 0] = (tick[0] * 25) % 255
        arr[20:100, 40:200, 1] = 200
        return arr

    async def _run() -> None:
        loop = asyncio.get_running_loop()

        async def _send(kind: int, pts_us: int, w: int, h: int, data: bytes) -> None:
            emitted.append((kind, pts_us, w, h, data))

        streamer = PcScreenStreamer(
            send_video_coro_fn=_send,
            loop=loop,
            max_height=180,
            fps=15,
            bitrate_bps=800_000,
            frame_grabber=_grab,
        )
        streamer.start()
        deadline = time.monotonic() + 4.0
        while time.monotonic() < deadline and not any(k == VIDEO_KIND_DATA for k, *_ in emitted):
            await asyncio.sleep(0.05)
        streamer.stop()

    asyncio.run(_run())
    configs = [p for k, _, _, _, p in emitted if k == VIDEO_KIND_CONFIG]
    frames = [p for k, _, _, _, p in emitted if k == VIDEO_KIND_DATA]
    assert configs and frames
    assert extract_annexb_sps_pps(configs[0]) == configs[0]

    codec = av.CodecContext.create("h264", "r")
    codec.thread_count = 1
    decoded = []
    # SPS/PPS config is consumed together with the following access unit
    for pkt_bytes in [configs[0] + frames[0], *frames[1:]]:
        for f in codec.decode(av.Packet(pkt_bytes)):
            decoded.append(f)
    for f in codec.decode(None):
        decoded.append(f)
    assert len(decoded) >= 1
    assert decoded[0].width == 320 and decoded[0].height == 180


def test_phone_window_pc_control_default_off_deny_allow_and_stop(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication(["PocketDeckTests"])
    settings = Settings(path=tmp_path / "settings.json", local_mode=True)
    settings["port"] = 0
    settings["download_dir"] = str(tmp_path / "dl")
    assert settings["allow_pc_control"] is False

    injected: list[dict] = []
    win = PhoneWindow(settings=settings, open_audio_device=False, enable_tray=False)
    win.backend.pc_remote.input_ctrl = PcInputController(
        rect_fn=lambda: (0, 0, 320, 180),
        metrics_fn=lambda idx: {0: 320, 1: 180, 76: 0, 77: 0, 78: 320, 79: 180}.get(idx, 0),
        send_fn=lambda batch: injected.extend(batch),
    )
    win.backend.pc_remote._frame_grabber = lambda: np.full((180, 320, 3), 90, dtype=np.uint8)
    win.show()
    app.processEvents()

    def _connect(video_sink: list[tuple[int, bytes]]):
        return win.backend.submit(
            connect_decklink(
                "127.0.0.1",
                win.backend.host_port,
                win.settings.active_password(),
                client_id="777888999",
                client_name="Test Phone",
                platform="android",
                callbacks=SessionCallbacks(
                    on_video=lambda kind, _pts, _w, _h, data: video_sink.append((kind, data))
                ),
                download_dir=tmp_path / "phone_dl",
            )
        ).result(timeout=8)

    try:
        # 1. Default OFF: no consent prompt, no video, no control injection
        prompts: list[str] = []
        win._pc_consent_fn = lambda _p, name, *_a: (prompts.append(name), True)[1]
        v1: list[tuple[int, bytes]] = []
        s1 = _connect(v1)
        assert _pump_until(lambda: win.backend.active_mode == "decklink")
        win.backend.submit(s1.send_control("touch_down", nx=0.5, ny=0.5)).result(timeout=5)
        time.sleep(0.25)
        app.processEvents()
        assert prompts == [] and v1 == [] and injected == [] and win._pc_banner is None
        win.backend.submit(win.backend.disconnect_active()).result(timeout=5)
        assert _pump_until(lambda: win.backend.active_mode == "")

        # 2. Enabled but user clicks Deny: no banner, no video, no control injection
        settings["allow_pc_control"] = True
        win._pc_consent_fn = lambda _p, name, *_a: (prompts.append(f"deny:{name}"), False)[1]
        v2: list[tuple[int, bytes]] = []
        s2 = _connect(v2)
        assert _pump_until(lambda: "deny:Test Phone" in prompts)
        win.backend.submit(s2.send_control("touch_down", nx=0.5, ny=0.5)).result(timeout=5)
        time.sleep(0.25)
        app.processEvents()
        assert v2 == [] and injected == [] and win._pc_banner is None
        win.backend.submit(win.backend.disconnect_active()).result(timeout=5)
        assert _pump_until(lambda: win.backend.active_mode == "")

        # 3. Enabled and user clicks Allow: banner appears, video streams, control works, stop button disconnects
        win._pc_consent_fn = lambda _p, name, *_a: (prompts.append(f"allow:{name}"), True)[1]
        v3: list[tuple[int, bytes]] = []
        s3 = _connect(v3)
        assert _pump_until(lambda: win._pc_banner is not None and win._pc_banner.isVisible(), timeout=5.0)
        assert _pump_until(
            lambda: any(k == VIDEO_KIND_CONFIG for k, _ in v3) and any(k == VIDEO_KIND_DATA for k, _ in v3),
            timeout=6.0,
        )
        win.backend.submit(s3.send_control("touch_down", nx=0.5, ny=0.5)).result(timeout=5)
        assert _pump_until(lambda: len(injected) >= 2, timeout=4.0)

        # The phone closes the viewer: video and control stop, the session stays; opening it asks again
        win.backend.submit(s3.send_control("view_stop")).result(timeout=5)
        assert _pump_until(lambda: win._pc_banner is None, timeout=5.0)
        assert injected[-1]["flags"] == 0x0004 and not s3.is_closed
        seen, asked = len(injected), len(prompts)
        win.backend.submit(s3.send_control("touch_down", nx=0.5, ny=0.5)).result(timeout=5)
        time.sleep(0.25)
        app.processEvents()
        frames = len(v3)
        time.sleep(0.25)
        app.processEvents()
        assert len(v3) == frames and len(injected) == seen
        win.backend.submit(s3.send_control("view_start")).result(timeout=5)
        assert _pump_until(lambda: win._pc_banner is not None and len(prompts) == asked + 1, timeout=5.0)
        win.backend.submit(s3.send_control("view_start")).result(timeout=5)  # no second question
        win.backend.submit(s3.send_control("touch_down", nx=0.5, ny=0.5)).result(timeout=5)
        assert _pump_until(lambda: len(injected) > seen, timeout=4.0)
        assert len(prompts) == asked + 1

        # Click Stop Control button on banner -> disconnects and releases held mouse button
        win._pc_banner.stop_btn.click()
        assert _pump_until(lambda: win._pc_banner is None and s3.is_closed, timeout=5.0)
        assert any(ev.get("kind") == "mouse" and ev.get("flags") == 0x0004 for ev in injected)
    finally:
        win._quit_app()
        app.processEvents()
