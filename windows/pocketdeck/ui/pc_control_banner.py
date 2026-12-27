"""Explicit consent prompt and always-on-top warning banner for phone-to-PC remote control."""
from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMessageBox, QPushButton, QWidget

from ..lang import t
from .theme import APP_QSS, CLAY


def ask_pc_control_consent(parent: QWidget | None, peer_name: str, peer_id: str, remote_ip: str) -> bool:
    """Ask the PC user before sharing the PC screen or allowing input. Default button is Deny."""
    box = QMessageBox(parent)
    box.setStyleSheet(APP_QSS)
    box.setWindowTitle(t("Yêu cầu điều khiển PC"))
    box.setIcon(QMessageBox.Icon.Warning)
    box.setTextFormat(Qt.TextFormat.PlainText)  # the name comes from the other device
    box.setText(
        t("{} (ID: {}, IP: {}) muốn xem màn hình và điều khiển PC này.\nBạn có cho phép không?").format(
            peer_name or "Thiết bị",
            peer_id or "—",
            remote_ip or "—",
        )
    )
    allow_btn = box.addButton(t("Cho phép"), QMessageBox.ButtonRole.AcceptRole)
    deny_btn = box.addButton(t("Từ chối"), QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(deny_btn)
    box.setEscapeButton(deny_btn)
    box.exec()
    return box.clickedButton() is allow_btn


class PcControlBanner(QWidget):
    """Always-visible top warning bar with an instant disconnect button during remote PC control."""

    def __init__(self, peer_name: str, on_stop: Callable[[], None]):
        super().__init__()
        self._on_stop = on_stop
        self._notified = False
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setStyleSheet(
            f"QWidget {{ background: {CLAY}; border-radius: 10px; }}"
            "QLabel { color: #ffffff; font-weight: bold; font-size: 13px; border: none; }"
            f"QPushButton {{ background: #ffffff; color: {CLAY}; font-weight: bold; "
            "border: none; border-radius: 6px; padding: 6px 12px; }"
            "QPushButton:hover { background: #F0EEE6; }"
        )

        self.label = QLabel(t("Đang bị điều khiển bởi: {}").format(peer_name or "Thiết bị"))
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.stop_btn = QPushButton(t("Ngắt điều khiển ngay"))
        self.stop_btn.clicked.connect(self._trigger_stop)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 8, 14, 8)
        layout.setSpacing(12)
        layout.addWidget(self.label)
        layout.addWidget(self.stop_btn)
        self.adjustSize()

        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            x = geo.x() + (geo.width() - self.width()) // 2
            y = geo.y() + 10
            self.move(x, y)

    def _trigger_stop(self) -> None:
        if self._notified:
            return
        self._notified = True
        self._on_stop()
        self.close()

    def closeEvent(self, event) -> None:  # noqa: N802
        if not self._notified:
            self._notified = True
            self._on_stop()
        super().closeEvent(event)
