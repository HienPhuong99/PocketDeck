"""Tests for G5: Vietnamese/English Windows UI localization."""
from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from pocketdeck import lang  # noqa: E402
from pocketdeck.adb.manager import AdbManager  # noqa: E402
from pocketdeck.config import Settings  # noqa: E402
from pocketdeck.discovery import LanDiscovery  # noqa: E402
from pocketdeck.ui import (  # noqa: E402
    AppLauncherDialog,
    ConnectDialog,
    PhoneWindow,
    PhotosDialog,
    SettingsDialog,
)


def test_lang_translation_helpers() -> None:
    try:
        assert lang.use("vi") == "vi"
        assert lang.t("Cài đặt PocketDeck") == "Cài đặt PocketDeck"
        assert lang.t("Khớp 3 / 10 ứng dụng") == "Khớp 3 / 10 ứng dụng"

        assert lang.use("en") == "en"
        assert lang.t("Cài đặt PocketDeck") == "PocketDeck Settings"
        assert lang.t("Khớp 3 / 10 ứng dụng") == "Matched 3 / 10 apps"
        assert lang.t("Đã chọn 4 mục (1.2 MB). Lưu vào D:\\Photos") == "4 selected (1.2 MB). Saving to D:\\Photos"
        assert lang.t("Chưa chép về PC\nTất cả") == "Not on this PC yet\nAll"
        assert lang.t("Chuỗi chưa có bản dịch") == "Chuỗi chưa có bản dịch"
    finally:
        lang.use("vi")


def test_settings_switch_updates_ui_dialogs(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication(["PocketDeckTests"])
    settings = Settings(path=tmp_path / "settings.json", local_mode=True)
    settings["port"] = 0
    settings["download_dir"] = str(tmp_path / "dl")

    try:
        # Default is Vietnamese
        assert settings["language"] == "vi"
        dlg_vi = SettingsDialog(settings)
        assert dlg_vi.windowTitle() == "Cài đặt PocketDeck"
        # Switch to English via dialog
        en_idx = dlg_vi.lang_combo.findData("en")
        assert en_idx >= 0
        dlg_vi.lang_combo.setCurrentIndex(en_idx)
        dlg_vi._save_and_accept()
        assert settings["language"] == "en"
        assert lang.current == "en"

        dlg_en = SettingsDialog(settings)
        assert dlg_en.windowTitle() == "PocketDeck Settings"

        disc = LanDiscovery(settings.device_id, settings["name"], 0, udp_port=0, enable_mdns=False)
        conn = ConnectDialog(
            settings=settings,
            discovery=disc,
            adb=AdbManager(),
            host_port_fn=lambda: 7200,
            on_connect_decklink=lambda *_a: None,
            on_connect_adb=lambda *_a: None,
        )
        assert conn.windowTitle() == "Connect PocketDeck — Control & File Transfer"
        conn.close()

        launcher = AppLauncherDialog(parent=None, load_apps_fn=lambda: [], on_open=lambda *_a: None)
        assert launcher.windowTitle() == "Open App or Link"
        launcher.close()

        photos = PhotosDialog(
            parent=None,
            adb=AdbManager(),
            serial="S1",
            dest_folder=tmp_path / "photos",
            index_path=tmp_path / "idx.json",
        )
        assert photos.windowTitle() == "Copy Photos & Videos from Phone (read-only)"
        photos.close()

        win = PhoneWindow(settings=settings, open_audio_device=False, enable_tray=False)
        try:
            menu_texts = [a.text() for a in win._build_menu().actions() if a.text()]
            assert any("Settings..." in txt for txt in menu_texts)
            assert any("Quit PocketDeck" in txt for txt in menu_texts)
        finally:
            win._quit_app()
            app.processEvents()
    finally:
        lang.use("vi")
