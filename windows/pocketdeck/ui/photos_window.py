"""Read-only dialog to copy new photos and videos from Android over ADB."""
from __future__ import annotations

import contextlib
import datetime
import os
import subprocess
import threading
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QItemSelection, QItemSelectionModel, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..adb.manager import AdbManager
from ..adb.photos import (
    ALL,
    NEW,
    PERIODS,
    CopyResult,
    MediaItem,
    PhotoSyncIndex,
    copy_media,
    list_media,
    target_path,
)
from ..lang import t
from .theme import APP_QSS, format_bytes


class PhotosDialog(QDialog):
    """Browse and copy photos/videos from Android without modifying or deleting anything on the phone."""

    listed = Signal(object, str)  # list[MediaItem] | None, error
    progressed = Signal(object, object, str)  # done_bytes, total_bytes, filename
    ended = Signal(object, str)  # CopyResult | None, error

    def __init__(
        self,
        parent: QWidget | None,
        adb: AdbManager,
        serial: str,
        dest_folder: Path,
        index_path: Path,
        on_folder_changed: Callable[[Path], None] | None = None,
        on_saved: Callable[[Path, int], None] | None = None,
    ):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(t("Chép ảnh & video từ điện thoại (chỉ đọc)"))
        self.setStyleSheet(APP_QSS)
        self.resize(520, 560)

        self.adb = adb
        self.serial = serial
        self.dest_folder = Path(dest_folder)
        self.index = PhotoSyncIndex(index_path)
        self._on_folder_changed = on_folder_changed
        self._on_saved = on_saved

        self.items: list[MediaItem] = []
        self._stop_event = threading.Event()
        self._copying = False

        # Folder row
        folder_row = QHBoxLayout()
        self.folder_lbl = QLabel(t("Lưu vào: {}").format(self.dest_folder))
        self.folder_lbl.setWordWrap(True)
        self.folder_lbl.setTextFormat(Qt.TextFormat.PlainText)
        self.change_dir_btn = QPushButton(t("Đổi thư mục..."))
        self.change_dir_btn.setAutoDefault(False)
        self.change_dir_btn.clicked.connect(self._change_folder)
        self.open_dir_btn = QPushButton(t("Mở thư mục"))
        self.open_dir_btn.setAutoDefault(False)
        self.open_dir_btn.clicked.connect(self._open_folder)
        folder_row.addWidget(self.folder_lbl, 1)
        folder_row.addWidget(self.change_dir_btn)
        folder_row.addWidget(self.open_dir_btn)

        # Period filter
        self.period = QComboBox()
        for label, value in PERIODS:
            self.period.addItem(t(label), value)
        self.period.activated.connect(self.apply_filter)

        # Media list
        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list.setUniformItemSizes(True)
        self.list.itemSelectionChanged.connect(self._update_summary)

        # Progress & summary
        self.bar = QProgressBar()
        self.bar.setMaximum(1000)
        self.bar.setVisible(False)
        self.note = QLabel("Đang quét ảnh & video trên điện thoại...")
        self.note.setWordWrap(True)
        self.note.setTextFormat(Qt.TextFormat.PlainText)

        # Bottom buttons
        btn_row = QHBoxLayout()
        self.again_btn = QPushButton(t("Đọc lại"))
        self.again_btn.setAutoDefault(False)
        self.again_btn.clicked.connect(self.read)
        self.go_btn = QPushButton(t("Chép"))
        self.go_btn.setObjectName("PrimaryBtn")
        self.go_btn.setDefault(True)
        self.go_btn.clicked.connect(self._on_go_clicked)
        btn_row.addWidget(self.again_btn)
        btn_row.addStretch(1)
        btn_row.addWidget(self.go_btn)

        root = QVBoxLayout(self)
        root.setSpacing(8)
        root.addLayout(folder_row)
        root.addWidget(self.period)
        root.addWidget(self.list, 1)
        root.addWidget(self.bar)
        root.addWidget(self.note)
        root.addLayout(btn_row)

        self.listed.connect(self._on_listed)
        self.progressed.connect(self._on_progress)
        self.ended.connect(self._on_copy_ended)
        self.finished.connect(lambda _res: self._stop_event.set())

        self.read()

    def _emit(self, sig, *args) -> None:
        with contextlib.suppress(RuntimeError):
            sig.emit(*args)

    def _set_busy(self, busy: bool) -> None:
        for w in (self.period, self.list, self.again_btn, self.change_dir_btn):
            w.setEnabled(not busy)
        if not self._copying:
            self.go_btn.setEnabled(not busy)

    def _change_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Chọn thư mục lưu ảnh & video", str(self.dest_folder))
        if not chosen:
            return
        self.dest_folder = Path(chosen)
        self.folder_lbl.setText(f"Lưu vào: {self.dest_folder}")
        if self._on_folder_changed is not None:
            self._on_folder_changed(self.dest_folder)
        if self.items:
            self._populate_items("")

    def _open_folder(self) -> None:
        try:
            self.dest_folder.mkdir(parents=True, exist_ok=True)
            if os.name == "nt":
                os.startfile(str(self.dest_folder))  # type: ignore[attr-defined]
            else:
                subprocess.Popen(["xdg-open", str(self.dest_folder)])
        except Exception as exc:
            self.note.setText(f"Không mở được thư mục: {exc}")

    def read(self) -> None:
        self.items = []
        self.list.clear()
        self._set_busy(True)
        self.note.setText("Đang quét ảnh & video trên điện thoại...")
        threading.Thread(target=self._worker_list, name="pocketdeck-photos-list", daemon=True).start()

    def _worker_list(self) -> None:
        try:
            found = list_media(self.adb, self.serial)
            self._emit(self.listed, found, "")
        except Exception as exc:
            self._emit(self.listed, None, str(exc))

    def _on_listed(self, items: list[MediaItem] | None, error: str) -> None:
        self._set_busy(False)
        if items is None:
            self.items = []
            self.list.clear()
            self.go_btn.setEnabled(False)
            self.note.setText(f"Không đọc được danh sách ảnh: {error}")
            return
        self.items = list(items)
        self._populate_items(error)

    def _populate_items(self, error: str) -> None:
        self.list.clear()
        for item in self.items:
            _dst, on_disk = target_path(self.dest_folder, item)
            in_index = self.index.is_recorded(self.serial, item)
            is_seen = on_disk or in_index
            kind = "Video" if item.is_video else "Ảnh"
            parts = [item.taken.strftime("%d/%m/%Y %H:%M"), kind, item.name, format_bytes(item.size)]
            if on_disk:
                parts.append("đã có trên PC")
            elif in_index:
                parts.append("đã chép trước đây")
            row = QListWidgetItem("  ·  ".join(parts))
            row.setData(Qt.ItemDataRole.UserRole, is_seen)
            self.list.addItem(row)
        if error:
            self.go_btn.setEnabled(False)
            self.note.setText(error)
        else:
            self.apply_filter()

    def apply_filter(self) -> None:
        mode = self.period.currentData()
        now = datetime.datetime.now().astimezone()
        model = self.list.model()
        selection = QItemSelection()
        start: int | None = None

        for i, item in enumerate([*self.items, None]):
            if item is None:
                wanted = False
            elif mode == ALL:
                wanted = True
            elif mode == NEW:
                wanted = not bool(self.list.item(i).data(Qt.ItemDataRole.UserRole))
            else:
                wanted = (now - item.taken) < datetime.timedelta(days=int(mode))

            if wanted and start is None:
                start = i
            elif not wanted and start is not None:
                selection.select(model.index(start, 0), model.index(i - 1, 0))
                start = None

        self.list.selectionModel().select(selection, QItemSelectionModel.SelectionFlag.ClearAndSelect)
        self._update_summary()

    def selected_items(self) -> list[MediaItem]:
        return [self.items[idx.row()] for idx in self.list.selectedIndexes()]

    def _update_summary(self) -> None:
        chosen = self.selected_items()
        if not self._copying:
            self.go_btn.setEnabled(bool(chosen))
        total_sz = sum(max(0, item.size) for item in chosen)
        if not self.items:
            text = t("Không thấy ảnh hay video nào trong DCIM, Pictures, Movies.")
        elif not chosen and self.period.currentData() == NEW:
            text = t("Mọi ảnh và video đều đã được chép về PC.")
        else:
            text = t("Đã chọn {} mục ({}). Lưu vào {}").format(len(chosen), format_bytes(total_sz), self.dest_folder)
        self.note.setText(text + "\n" + t("Chế độ chỉ đọc: tuyệt đối không xoá hay sửa tệp trên điện thoại."))

    def _on_go_clicked(self) -> None:
        if self._copying:
            self._stop_event.set()
            self.go_btn.setEnabled(False)
            self.note.setText("Đang dừng sau tệp hiện tại...")
            return
        chosen = self.selected_items()
        if not chosen:
            return
        self._copying = True
        self._stop_event.clear()
        self._set_busy(True)
        self.bar.setValue(0)
        self.bar.setVisible(True)
        self.go_btn.setText("Dừng")
        self.go_btn.setEnabled(True)
        self.note.setText("Đang chép ảnh & video (chỉ đọc trên điện thoại)...")
        threading.Thread(target=self._worker_copy, args=(chosen,), name="pocketdeck-photos-copy", daemon=True).start()

    def _worker_copy(self, chosen: list[MediaItem]) -> None:
        try:
            res = copy_media(
                adb=self.adb,
                serial=self.serial,
                items=chosen,
                dest_folder=self.dest_folder,
                index=self.index,
                progress=lambda done, total, name: self._emit(self.progressed, done, total, name),
                stopped=self._stop_event.is_set,
            )
            self._emit(self.ended, res, "")
        except Exception as exc:
            self._emit(self.ended, None, str(exc))

    def _on_progress(self, done_bytes: int, total_bytes: int, filename: str) -> None:
        pct = int(round((done_bytes / max(1, total_bytes)) * 1000))
        self.bar.setValue(max(0, min(1000, pct)))
        self.note.setText(f"Đang chép: {filename}")

    def _on_copy_ended(self, result: CopyResult | None, error: str) -> None:
        self._copying = False
        self.bar.setVisible(False)
        self.go_btn.setText("Chép")
        self._set_busy(False)
        self.index.load()
        self._populate_items("")
        if error:
            self.note.setText(f"Lỗi khi chép: {error}")
            return
        if result is not None:
            copied_n = len(result.copied)
            if copied_n and self._on_saved is not None:
                self._on_saved(self.dest_folder, copied_n)
            parts = [f"Đã chép {copied_n} mục mới"]
            if result.skipped:
                parts.append(f"bỏ qua {result.skipped} mục đã có")
            if result.missed:
                parts.append(f"{result.missed} mục lỗi")
            if result.stopped:
                parts.append("đã dừng")
            self.note.setText(" · ".join(parts) + f".\nThư mục: {self.dest_folder}")
