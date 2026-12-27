"""Tests for G3: CH_NOTIFICATION forwarding and opt-in Windows display."""
from __future__ import annotations

import asyncio
import os
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from pocketdeck.config import Settings  # noqa: E402
from pocketdeck.protocol.framing import CH_NOTIFICATION  # noqa: E402
from pocketdeck.protocol.session import (  # noqa: E402
    DeckLinkHostServer,
    SessionCallbacks,
    connect_decklink,
)
from pocketdeck.ui import PhoneWindow  # noqa: E402
from pocketdeck.ui.notifications import PhoneNotificationCenter, format_phone_notification  # noqa: E402


def test_format_phone_notification() -> None:
    assert CH_NOTIFICATION == 0x09
    assert format_phone_notification({"op": "removed", "key": "k1"}) is None
    assert format_phone_notification({"op": "posted", "title": "", "text": "  "}) is None
    header, body = format_phone_notification(
        {
            "op": "posted",
            "app_name": "Máy tính",
            "title": "Hẹn giờ",
            "text": "Hết giờ! " * 40,
        }
    )
    assert header == "Máy tính · Hẹn giờ"
    assert len(body) <= 220

    h2, b2 = format_phone_notification({"op": "posted", "app_name": "Zalo", "title": "Zalo", "text": "Xin chào"})
    assert h2 == "Zalo" and b2 == "Xin chào"


def test_notification_center_opt_in_and_dedupe() -> None:
    center = PhoneNotificationCenter(dedupe_window_sec=5.0)
    shown: list[tuple[str, str]] = []
    hints: list[str] = []
    fake_tray = SimpleNamespace(
        isVisible=lambda: True,
        showMessage=lambda title, body, *_args: shown.append((title, body)),
    )
    msg = {
        "op": "posted",
        "key": "0|com.example|1",
        "package": "com.example",
        "app_name": "Thử nghiệm",
        "title": "Thông báo mới",
        "text": "Nội dung thử",
    }

    # Off by default -> ignored
    assert center.handle(msg, enabled=False, tray=fake_tray, hint_cb=hints.append, now=10.0) is False
    assert shown == [] and hints == [] and len(center.history) == 0

    # Enabled -> shown once, deduplicated inside window, allowed after window
    assert center.handle(msg, enabled=True, tray=fake_tray, hint_cb=hints.append, now=10.0) is True
    assert center.handle(msg, enabled=True, tray=fake_tray, hint_cb=hints.append, now=12.0) is False
    assert center.handle(msg, enabled=True, tray=fake_tray, hint_cb=hints.append, now=16.0) is True
    assert len(shown) == 2 and len(hints) == 2 and len(center.history) == 2


def test_ch_notification_roundtrip_encrypted(tmp_path: Path) -> None:
    async def _run() -> None:
        got: list[dict] = []
        done = asyncio.Event()
        srv = DeckLinkHostServer(
            device_id="111222333",
            device_name="Phone",
            password_provider=lambda: "123456",
            host="127.0.0.1",
            port=0,
            platform="android",
            download_dir=tmp_path,
        )
        port = await srv.start()
        try:
            def _on_notif(msg: dict) -> None:
                got.append(msg)
                done.set()

            client = await connect_decklink(
                host="127.0.0.1",
                port=port,
                password="123456",
                client_id="444555666",
                client_name="PC",
                callbacks=SessionCallbacks(on_notification=_on_notif),
                download_dir=tmp_path,
            )
            try:
                srv_session = next(iter(srv.sessions))
                payload = {
                    "op": "posted",
                    "key": "k1",
                    "package": "com.example.app",
                    "app_name": "Ứng dụng",
                    "title": "Xin chào",
                    "text": "Tin nhắn tiếng Việt có dấu",
                    "ts": 1730000000000,
                }
                await srv_session.send_notification(payload)
                await asyncio.wait_for(done.wait(), timeout=3.0)
                assert got == [payload]
            finally:
                await client.close()
        finally:
            await srv.stop()

    asyncio.run(_run())


def test_phone_window_notifications_default_off(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication(["PocketDeckTests"])
    settings = Settings(path=tmp_path / "settings.json", local_mode=True)
    settings["port"] = 0
    settings["download_dir"] = str(tmp_path / "dl")
    assert settings["show_phone_notifications"] is False

    win = PhoneWindow(settings=settings, open_audio_device=False, enable_tray=False)
    try:
        win._on_phone_notification(
            {"op": "posted", "key": "k1", "app_name": "Test", "title": "Title", "text": "Body"}
        )
        assert len(win.notifications.history) == 0

        win.settings["show_phone_notifications"] = True
        assert settings["show_phone_notifications"] is True
        win._on_phone_notification(
            {"op": "posted", "key": "k2", "app_name": "Test", "title": "Title", "text": "Body"}
        )
        assert len(win.notifications.history) == 1
    finally:
        win._quit_app()
        app.processEvents()
