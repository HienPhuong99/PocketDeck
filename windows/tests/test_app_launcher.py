"""Tests for G1: ADB app/URL launcher (adb/apps.py and ui/app_launcher.py)."""
from __future__ import annotations

import os
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, Qt  # noqa: E402
from PySide6.QtGui import QKeyEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from pocketdeck.adb.apps import (  # noqa: E402
    AndroidApp,
    derive_label,
    fold,
    launch_app,
    list_launchable_apps,
    match_apps,
    normalize_url,
    open_url,
    parse_pm_packages,
    parse_query_activities,
)
from pocketdeck.adb.manager import AdbManager  # noqa: E402
from pocketdeck.config import Settings  # noqa: E402
from pocketdeck.ui import AppLauncherDialog, PhoneWindow  # noqa: E402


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


def test_fold_and_normalize_url() -> None:
    assert fold("Máy Tính Điện Thoại") == "may tinh dien thoai"
    assert fold("ĐỒNG HỒ") == "dong ho"

    assert normalize_url("example.com") == "https://example.com"
    assert normalize_url("http://example.com/a?x=1&y=2") == "http://example.com/a?x=1&y=2"
    assert normalize_url("  https://vnexpress.net/tin-tuc  ") == "https://vnexpress.net/tin-tuc"
    assert normalize_url("") is None
    assert normalize_url("may tinh") is None
    assert normalize_url("javascript:alert(1)") is None
    assert normalize_url("file:///etc/passwd") is None
    assert normalize_url("intent://scan/#Intent;end") is None
    assert normalize_url("data:text/html,<script>") is None
    assert normalize_url("https://example.com/a b") is None
    assert normalize_url("https://example.com/\nfoo") is None


def test_parse_derive_and_match_apps() -> None:
    raw_query = """
2 activities found:
  Activity #0:
    com.miui.calculator/.cal.CalculatorActivity
  Activity #1:
    com.miui.calculator/.other.SecondActivity
  Activity #2:
    com.android.chrome/com.google.android.apps.chrome.Main
  Activity #3:
    com.example.myCoolApp/.MainActivity
    not a valid line
"""
    apps = parse_query_activities(raw_query)
    assert [a.package for a in apps] == [
        "com.miui.calculator",
        "com.android.chrome",
        "com.example.myCoolApp",
    ]
    assert apps[0].alt_label == "Máy tính"
    assert apps[1].alt_label == "Trình duyệt"
    assert derive_label("com.example.myCoolApp") == ("My Cool App", "")
    assert derive_label("com.vendor.demo.app") == ("Demo", "")

    pm_apps = parse_pm_packages("package:com.zing.zalo\npackage:bad;id\npackage:com.android.settings\n", include_unknown=False)
    assert [a.package for a in pm_apps] == ["com.android.settings", "com.zing.zalo"]

    # Vietnamese accent-insensitive matching
    assert [a.package for a in match_apps(apps, "may tinh")] == ["com.miui.calculator"]
    assert [a.package for a in match_apps(apps, "trinh duyet")] == ["com.android.chrome"]
    assert [a.package for a in match_apps(apps, "cool")] == ["com.example.myCoolApp"]
    assert [a.package for a in match_apps(apps, "calculator")] == ["com.miui.calculator"]

    # Recent ordering when query is empty
    ordered = match_apps(apps, "", recent=["com.example.myCoolApp", "com.android.chrome"])
    assert [a.package for a in ordered[:2]] == ["com.example.myCoolApp", "com.android.chrome"]


def test_adb_list_launch_and_open_url_safety() -> None:
    calls: list[list[str]] = []

    class MockAdb(AdbManager):
        def __init__(self, query_out: str, am_fail: bool = False) -> None:
            self.adb_path = Path(__file__)
            self.scrcpy_server_path = None
            self._query_out = query_out
            self._am_fail = am_fail

        def run(self, args, serial=None, timeout=15.0, check=True):
            calls.append(list(args))
            cmd = args[1] if len(args) > 1 else ""
            if "query-activities" in cmd:
                return SimpleNamespace(returncode=0, stdout=self._query_out.encode("utf-8"), stderr=b"")
            if "pm list packages -3" in cmd:
                return SimpleNamespace(returncode=0, stdout=b"package:com.custom.notes\n", stderr=b"")
            if "pm list packages -s" in cmd:
                return SimpleNamespace(
                    returncode=0,
                    stdout=b"package:com.android.settings\npackage:com.android.internal.hidden\n",
                    stderr=b"",
                )
            if "am start -n" in cmd and self._am_fail:
                return SimpleNamespace(returncode=0, stdout=b"Error: Activity not started", stderr=b"")
            return SimpleNamespace(returncode=0, stdout=b"OK", stderr=b"")

    adb = MockAdb("com.android.settings/.Settings\n")
    found = list_launchable_apps(adb, "S1")
    assert len(found) == 1 and found[0].activity == "com.android.settings/.Settings"

    # Fallback when query-activities returns nothing
    adb_fb = MockAdb("", am_fail=True)
    fb_apps = list_launchable_apps(adb_fb, "S1")
    assert {a.package for a in fb_apps} == {"com.custom.notes", "com.android.settings"}

    # am start -n succeeds
    calls.clear()
    launch_app(adb, "S1", "com.android.settings", "com.android.settings/.Settings")
    assert len(calls) == 1 and "am start -n" in calls[0][1]

    # am start -n reports Error: -> falls back to monkey
    calls.clear()
    launch_app(adb_fb, "S1", "com.android.settings", "com.android.settings/.Settings")
    assert len(calls) == 2 and "monkey -p com.android.settings" in calls[1][1]

    # Reject injection attempts
    with pytest.raises(ValueError):
        launch_app(adb, "S1", "com.evil; rm -rf /")
    with pytest.raises(ValueError):
        launch_app(adb, "S1", "com.android.settings", "com.other/.Main")

    # Safely quote URL containing '&' and '?'
    calls.clear()
    opened = open_url(adb, "S1", "example.com/search?a=1&b=2")
    assert opened == "https://example.com/search?a=1&b=2"
    assert calls[0][1] == "am start -a android.intent.action.VIEW -d 'https://example.com/search?a=1&b=2'"

    with pytest.raises(ValueError):
        open_url(adb, "S1", "javascript:alert(1)")


def test_app_launcher_dialog_and_ctrl_o_shortcut(tmp_path: Path, monkeypatch) -> None:
    app = QApplication.instance() or QApplication(["PocketDeckTests"])
    QApplication.clipboard().setText("https://openai.com/research")

    sample_apps = [
        AndroidApp("com.android.settings", "Settings", "Cài đặt", "com.android.settings/.Settings"),
        AndroidApp("com.miui.calculator", "Calculator", "Máy tính", "com.miui.calculator/.cal.CalculatorActivity"),
    ]
    opened: list[tuple[str, str, str]] = []

    dlg = AppLauncherDialog(
        parent=None,
        load_apps_fn=lambda: sample_apps,
        on_open=lambda k, t, a: opened.append((k, t, a)),
        recent=("com.miui.calculator",),
    )
    assert _pump_until(lambda: len(dlg.apps) == 2)
    # Row 0 is clipboard URL suggestion, row 1 is recent Calculator
    assert dlg.list.count() == 3
    assert dlg.list.item(0).data(Qt.ItemDataRole.UserRole) == ("open_url", "https://openai.com/research", "")
    assert dlg.list.item(1).data(Qt.ItemDataRole.UserRole)[1] == "com.miui.calculator"

    # Arrow down selects Calculator; Enter opens it
    dlg.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Down, Qt.KeyboardModifier.NoModifier))
    assert dlg.list.currentRow() == 1
    dlg._open_selected()
    assert opened == [("launch", "com.miui.calculator", "com.miui.calculator/.cal.CalculatorActivity")]

    # Real-time filtering for typed domain
    opened.clear()
    dlg2 = AppLauncherDialog(
        parent=None,
        load_apps_fn=lambda: sample_apps,
        on_open=lambda k, t, a: opened.append((k, t, a)),
    )
    assert _pump_until(lambda: len(dlg2.apps) == 2)
    dlg2.line.setText("example.com")
    assert dlg2.list.count() == 1
    dlg2._open_selected()
    assert opened == [("open_url", "https://example.com", "")]

    # Ctrl+O triggers open_app_launcher on PhoneWindow; _resolve_adb_serial must not target wrong phone
    settings = Settings(path=tmp_path / "settings.json", local_mode=True)
    settings["port"] = 0
    settings["download_dir"] = str(tmp_path / "dl")
    win = PhoneWindow(settings=settings, open_audio_device=False, enable_tray=False)
    try:
        from pocketdeck.adb.manager import AdbDevice

        called = []
        monkeypatch.setattr(win, "open_app_launcher", lambda: called.append(True))
        win.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_O, Qt.KeyboardModifier.ControlModifier))
        assert called == [True]

        monkeypatch.setattr(win.backend.adb, "adb_path", Path(__file__))
        monkeypatch.setattr(
            win.backend.adb,
            "list_devices",
            lambda: [AdbDevice("EMU1", "device"), AdbDevice("USB2", "device")],
        )
        # Multiple ADB devices while idle -> do not guess
        win.backend.active_mode = ""
        win.backend.adb_serial = ""
        assert win._resolve_adb_serial() == ""

        # Exactly one ADB device while idle -> ok
        monkeypatch.setattr(win.backend.adb, "list_devices", lambda: [AdbDevice("EMU1", "device")])
        assert win._resolve_adb_serial() == "EMU1"

        # Active DeckLink session -> never fall through to an ADB device
        win.backend.active_mode = "decklink"
        assert win._resolve_adb_serial() == ""
        win.backend.active_mode = ""
    finally:
        win._quit_app()
        app.processEvents()
