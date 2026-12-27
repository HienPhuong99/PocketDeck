"""Quick Ctrl+O launcher dialog to open Android apps or web links over ADB."""
from __future__ import annotations

import contextlib
import threading
from typing import Callable, Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..adb.apps import AndroidApp, match_apps, normalize_url
from ..lang import t
from .theme import APP_QSS


class AppLauncherDialog(QDialog):
    """Search launchable Android apps (Vietnamese accent-insensitive) or open a URL."""

    loaded = Signal(object, str)  # list[AndroidApp] | None, error

    def __init__(
        self,
        parent: QWidget | None,
        load_apps_fn: Callable[[], list[AndroidApp]],
        on_open: Callable[[str, str, str], None],
        recent: Sequence[str] = (),
    ):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(t("Mở ứng dụng hoặc link"))
        self.setStyleSheet(APP_QSS)
        self.resize(380, 440)

        self._load_apps_fn = load_apps_fn
        self._on_open = on_open
        self._recent = list(recent)
        self.apps: list[AndroidApp] = []
        self._load_error = ""
        self._loading = True

        self.line = QLineEdit()
        self.line.setPlaceholderText(t("Tên ứng dụng hoặc địa chỉ web..."))

        self.list = QListWidget()
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self.status_lbl = QLabel(t("Đang đọc danh sách ứng dụng..."))
        self.status_lbl.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        layout.addWidget(self.line)
        layout.addWidget(self.list, 1)
        layout.addWidget(self.status_lbl)

        self.line.textChanged.connect(self.refresh_list)
        self.line.returnPressed.connect(self._open_selected)
        self.list.itemDoubleClicked.connect(lambda _item: self._open_selected())
        self.loaded.connect(self._on_apps_loaded)

        self.refresh_list()
        self.line.setFocus()
        threading.Thread(target=self._worker_load, name="pocketdeck-load-apps", daemon=True).start()

    def _emit_loaded(self, apps: list[AndroidApp] | None, error: str) -> None:
        with contextlib.suppress(RuntimeError):
            self.loaded.emit(apps, error)

    def _worker_load(self) -> None:
        try:
            apps = list(self._load_apps_fn() or ())
            self._emit_loaded(apps, "")
        except Exception as exc:
            self._emit_loaded(None, str(exc))

    def _on_apps_loaded(self, apps: list[AndroidApp] | None, error: str) -> None:
        self._loading = False
        if apps is None:
            self.apps = []
            self._load_error = error or "Không đọc được danh sách ứng dụng từ thiết bị."
        else:
            self.apps = list(apps)
            self._load_error = ""
        self.refresh_list()

    def _clipboard_url(self) -> str | None:
        cb = QApplication.clipboard()
        if cb is None:
            return None
        txt = cb.text()[:2000]
        return normalize_url(txt)

    def refresh_list(self) -> None:
        text = self.line.text()
        self.list.clear()

        url_candidate = normalize_url(text) if text.strip() else self._clipboard_url()
        if url_candidate:
            item = QListWidgetItem(f"🌐 Mở {url_candidate}")
            item.setToolTip(url_candidate)
            item.setData(Qt.ItemDataRole.UserRole, ("open_url", url_candidate, ""))
            self.list.addItem(item)

        matches = match_apps(self.apps, text, self._recent)
        for app in matches:
            label = f"{app.label}  ·  {app.alt_label}" if app.alt_label and app.alt_label != app.label else app.label
            item = QListWidgetItem(label)
            item.setToolTip(app.package)
            item.setData(Qt.ItemDataRole.UserRole, ("launch", app.package, app.activity))
            self.list.addItem(item)

        if self.list.count() > 0:
            self.list.setCurrentRow(0)

        if self._loading:
            self.status_lbl.setText(t("Đang đọc danh sách ứng dụng..."))
        elif self._load_error:
            self.status_lbl.setText(f"Lỗi đọc ứng dụng: {self._load_error}")
        elif not self.apps:
            self.status_lbl.setText(t("Không tìm thấy ứng dụng nào trên thiết bị."))
        elif text.strip():
            self.status_lbl.setText(t("Khớp {} / {} ứng dụng").format(len(matches), len(self.apps)))
        else:
            self.status_lbl.setText(t("{} ứng dụng • Enter để mở, Esc để đóng").format(len(self.apps)))

    def keyPressEvent(self, event) -> None:  # noqa: N802
        key = event.key()
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Down) and self.list.count() > 0:
            step = 1 if key == Qt.Key.Key_Down else -1
            row = max(0, min(self.list.count() - 1, self.list.currentRow() + step))
            self.list.setCurrentRow(row)
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            return
        super().keyPressEvent(event)

    def _open_selected(self) -> None:
        item = self.list.currentItem()
        data = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        if not data:
            return
        kind, target, activity = data
        self._on_open(kind, target, activity)
        self.accept()
