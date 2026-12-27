"""Display forwarded Android phone notifications on Windows (opt-in, off by default)."""
from __future__ import annotations

import collections
import time
from typing import Any, Callable

from PySide6.QtWidgets import QSystemTrayIcon


def format_phone_notification(msg: dict[str, Any]) -> tuple[str, str] | None:
    """Return (header, body) for a forwarded notification, or None if it should be ignored."""
    if not isinstance(msg, dict):
        return None
    op = str(msg.get("op") or "posted").strip().lower()
    if op != "posted":
        return None

    app_name = str(msg.get("app_name") or msg.get("package") or "Điện thoại").strip()[:60]
    title = str(msg.get("title") or "").strip()[:120]
    text = str(msg.get("text") or "").strip()[:220]
    if not title and not text:
        return None

    if title and title.lower() != app_name.lower():
        header = f"{app_name} · {title}"
    else:
        header = title or app_name
    body = text or title
    return header[:120], body[:220]


class PhoneNotificationCenter:
    """Deduplicates and displays forwarded phone notifications when enabled."""

    def __init__(self, dedupe_window_sec: float = 5.0, max_history: int = 30):
        self.dedupe_window_sec = dedupe_window_sec
        self.history: collections.deque[dict[str, Any]] = collections.deque(maxlen=max_history)
        self._recent: dict[str, float] = {}

    def _is_duplicate(self, fingerprint: str, now: float) -> bool:
        expired = [k for k, ts in self._recent.items() if now - ts > self.dedupe_window_sec]
        for k in expired:
            del self._recent[k]
        if fingerprint in self._recent:
            return True
        self._recent[fingerprint] = now
        return False

    def handle(
        self,
        msg: dict[str, Any],
        enabled: bool,
        tray: QSystemTrayIcon | None = None,
        hint_cb: Callable[[str], None] | None = None,
        now: float | None = None,
    ) -> bool:
        if not enabled:
            return False
        formatted = format_phone_notification(msg)
        if formatted is None:
            return False
        header, body = formatted
        ts = time.monotonic() if now is None else now
        key = str(msg.get("key") or "")
        fingerprint = f"{key}|{header}|{body}"
        if self._is_duplicate(fingerprint, ts):
            return False

        self.history.appendleft({**msg, "header": header, "body": body})
        if tray is not None and tray.isVisible():
            try:
                tray.showMessage(header, body, QSystemTrayIcon.MessageIcon.Information, 5000)
            except Exception:
                pass
        if hint_cb is not None:
            hint_cb(f"🔔 {header}: {body[:48]}")
        return True
