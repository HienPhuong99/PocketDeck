"""A phone switched to Wi-Fi once is found again without the cable."""
from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from pocketdeck.adb import manager
from pocketdeck.adb.manager import AdbManager
from pocketdeck.ui.phone_window import AsyncBackend


class _Phone(AdbManager):
    def __init__(self) -> None:
        super().__init__(Path(__file__), Path(__file__))
        self.usb, self.tcp, self.refusals, self.connected = True, False, 2, False

    def run(self, args, serial=None, timeout=15.0, check=True):
        out = ""
        if args[0] == "tcpip":
            self.tcp = True
        elif args[0] == "connect":
            if not self.tcp or self.refusals:
                self.refusals -= 1
                out = f"failed to connect to {args[1]}"
            else:
                self.connected = True
        elif args[0] == "shell":
            out = "    inet 192.168.1.9/24 brd 192.168.1.255 scope global wlan0"
        elif args[0] == "devices":
            out = "List of devices attached\n" + "USB1 device\n" * self.usb + "192.168.1.9:5555 device\n" * self.connected
        return SimpleNamespace(returncode=0, stdout=out.encode(), stderr=b"")


def test_wifi_is_remembered_and_used_when_the_cable_is_gone(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(manager.time, "sleep", lambda _s: None)
    adb, saved, opened = _Phone(), [], []
    adb.on_wifi_addr = lambda: saved.append(dict(adb.wifi_addrs))
    assert adb.switch_to_wifi("USB1") == "192.168.1.9:5555"
    assert saved == [{"USB1": "192.168.1.9:5555"}]

    async def connect(serial: str) -> None:
        opened.append(serial)

    backend = SimpleNamespace(adb=adb, connect_adb_async=connect)
    assert asyncio.run(AsyncBackend._redial_adb(backend, "USB1"))
    adb.usb = False
    assert asyncio.run(AsyncBackend._redial_adb(backend, "USB1"))
    assert opened == ["USB1", "192.168.1.9:5555"]
    adb.connected, adb.refusals = False, 1
    assert not asyncio.run(AsyncBackend._redial_adb(backend, "USB1"))
