"""Virtual display (scrcpy new_display) launcher dialog and secondary viewer window for camera/display."""
from __future__ import annotations

import asyncio
import contextlib
import threading
import time
from pathlib import Path
from typing import Callable

import av
import numpy as np
from PySide6.QtCore import QObject, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..adb.apps import AndroidApp, match_apps
from ..adb.manager import AdbManager
from ..adb.stream import (
    AMOTION_EVENT_ACTION_DOWN,
    AMOTION_EVENT_ACTION_MOVE,
    AMOTION_EVENT_ACTION_UP,
    ScrcpyControlSerializer,
    ScrcpySession,
)
from ..config import default_media_dirs
from ..lang import t
from ..media.video import VideoDecoder, save_frame_png
from .theme import APP_QSS

VIRTUAL_DISPLAY_PRESETS = (
    ("Dọc 1080×1920 (320 dpi)", "1080x1920/320"),
    ("Ngang 1280×720 (240 dpi)", "1280x720/240"),
    ("Mặc định theo điện thoại", ""),
)


class VirtualDisplayDialog(QDialog):
    """Pick an app (or blank screen) and resolution to open in a scrcpy virtual display."""

    loaded = Signal(object, str)

    def __init__(
        self,
        parent: QWidget | None,
        load_apps_fn: Callable[[], list[AndroidApp]],
        on_launch: Callable[[str, str, str], None],
    ):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(t("Mở ứng dụng trong màn hình phụ"))
        self.setStyleSheet(APP_QSS)
        self.resize(400, 480)

        self._load_apps_fn = load_apps_fn
        self._on_launch = on_launch
        self.apps: list[AndroidApp] = []

        self.search = QLineEdit()
        self.search.setPlaceholderText(t("Tìm ứng dụng để mở riêng..."))
        self.search.textChanged.connect(self.refresh_list)

        self.list = QListWidget()
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.itemDoubleClicked.connect(lambda _item: self._accept_selected())

        self.preset = QComboBox()
        for label, spec in VIRTUAL_DISPLAY_PRESETS:
            self.preset.addItem(label, spec)

        self.status_lbl = QLabel("Đang đọc danh sách ứng dụng...")
        self.status_lbl.setWordWrap(True)

        btn_row = QHBoxLayout()
        cancel_btn = QPushButton(t("Huỷ"))
        cancel_btn.clicked.connect(self.reject)
        self.open_btn = QPushButton(t("Mở màn hình phụ"))
        self.open_btn.setObjectName("PrimaryBtn")
        self.open_btn.clicked.connect(self._accept_selected)
        btn_row.addStretch(1)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(self.open_btn)

        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        layout.addWidget(self.search)
        layout.addWidget(self.list, 1)
        layout.addWidget(QLabel(t("Kích thước màn hình phụ:")))
        layout.addWidget(self.preset)
        layout.addWidget(self.status_lbl)
        layout.addLayout(btn_row)

        self.loaded.connect(self._on_loaded)
        self.refresh_list()
        threading.Thread(target=self._worker, name="pocketdeck-vd-apps", daemon=True).start()

    def _worker(self) -> None:
        try:
            apps = list(self._load_apps_fn() or ())
            with contextlib.suppress(RuntimeError):
                self.loaded.emit(apps, "")
        except Exception as exc:
            with contextlib.suppress(RuntimeError):
                self.loaded.emit(None, str(exc))

    def _on_loaded(self, apps: list[AndroidApp] | None, error: str) -> None:
        if apps is None:
            self.apps = []
            self.status_lbl.setText(f"Không đọc được ứng dụng: {error}")
        else:
            self.apps = list(apps)
            self.status_lbl.setText(f"{len(self.apps)} ứng dụng • Màn hình phụ dùng riêng trên PC")
        self.refresh_list()

    def refresh_list(self) -> None:
        q = self.search.text()
        self.list.clear()
        blank = QListWidgetItem(t("— Màn hình phụ trống —"))
        blank.setData(Qt.ItemDataRole.UserRole, ("", "Màn hình phụ"))
        self.list.addItem(blank)

        for app in match_apps(self.apps, q):
            lbl = f"{app.label}  ·  {app.alt_label}" if app.alt_label and app.alt_label != app.label else app.label
            item = QListWidgetItem(lbl)
            item.setToolTip(app.package)
            item.setData(Qt.ItemDataRole.UserRole, (app.package, app.label))
            self.list.addItem(item)
        self.list.setCurrentRow(0)

    def _accept_selected(self) -> None:
        item = self.list.currentItem()
        data = item.data(Qt.ItemDataRole.UserRole) if item is not None else ("", "Màn hình phụ")
        package, label = data
        spec = str(self.preset.currentData() or "")
        self._on_launch(package, label, spec)
        self.accept()


class _ExtraBridge(QObject):
    frame_ready = Signal(object, int, int)
    status = Signal(str)


class _VideoCanvas(QWidget):
    def __init__(self, interactive: bool, on_touch, on_scroll):
        super().__init__()
        self.interactive = interactive
        self._on_touch = on_touch
        self._on_scroll = on_scroll
        self._qimage: QImage | None = None
        self._frame_buf: np.ndarray | None = None
        self.src_size: tuple[int, int] = (1080, 1920)
        self._touching = False
        self.setMinimumSize(280, 280)

    def set_frame(self, arr: np.ndarray | None, w: int, h: int) -> None:
        if w > 0 and h > 0:
            self.src_size = (w, h)
        if arr is not None:
            self._frame_buf = arr
            ih, iw, _ = arr.shape
            self._qimage = QImage(arr.data, iw, ih, iw * 4, QImage.Format.Format_ARGB32)
        self.update()

    def _image_rect(self) -> QRectF:
        sr = QRectF(0, 0, self.width(), self.height())
        if self._qimage is None:
            return sr
        iw, ih = max(1, self._qimage.width()), max(1, self._qimage.height())
        scale = min(sr.width() / iw, sr.height() / ih)
        dw, dh = iw * scale, ih * scale
        return QRectF((sr.width() - dw) / 2.0, (sr.height() - dh) / 2.0, dw, dh)

    def _norm(self, pos: QPointF) -> tuple[float, float]:
        ir = self._image_rect()
        nx = max(0.0, min(1.0, (pos.x() - ir.left()) / max(1.0, ir.width())))
        ny = max(0.0, min(1.0, (pos.y() - ir.top()) / max(1.0, ir.height())))
        return nx, ny

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#0b1120"))
        if self._qimage is not None:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            p.drawImage(self._image_rect(), self._qimage)
        p.end()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if not self.interactive or self._qimage is None:
            return
        if event.button() == Qt.MouseButton.LeftButton and self._image_rect().contains(event.position()):
            self._touching = True
            self._on_touch(AMOTION_EVENT_ACTION_DOWN, *self._norm(event.position()), *self.src_size)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._touching and self.interactive:
            self._on_touch(AMOTION_EVENT_ACTION_MOVE, *self._norm(event.position()), *self.src_size)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._touching:
            self._touching = False
            self._on_touch(AMOTION_EVENT_ACTION_UP, *self._norm(event.position()), *self.src_size)

    def wheelEvent(self, event) -> None:  # noqa: N802
        if not self.interactive or self._qimage is None:
            return
        if self._image_rect().contains(event.position()):
            nx, ny = self._norm(event.position())
            dy = event.angleDelta().y() / 120.0
            dx = event.angleDelta().x() / 120.0
            self._on_scroll(nx, ny, *self.src_size, dx, dy)


class ExtraDisplayWindow(QWidget):
    """Independent scrcpy window for either a virtual display or a phone camera stream."""

    def __init__(
        self,
        adb: AdbManager,
        serial: str,
        submit_coro: Callable,
        mode: str,
        title: str,
        display_spec: str = "",
        start_app: str = "",
        camera_facing: str = "back",
        max_size: int = 1280,
        max_fps: int = 30,
        bitrate_bps: int = 4_000_000,
    ):
        super().__init__()
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setObjectName("RootSurface")
        self.setStyleSheet(APP_QSS)
        self.adb = adb
        self.serial = serial
        self._submit = submit_coro
        self.mode = mode  # "virtual_display" | "camera"
        self.display_spec = display_spec
        self.start_app = start_app
        self.camera_facing = camera_facing or "back"
        self.max_size = max_size
        self.max_fps = max_fps
        self.bitrate_bps = bitrate_bps
        self._closed = False
        self._turns = 0  # quarter turns: the camera picture lies on its side when the phone stands upright
        self.session: ScrcpySession | None = None

        self.setWindowTitle(title)
        self.resize(520, 760) if mode == "virtual_display" and "720" not in display_spec else self.resize(760, 480)

        self._bridge = _ExtraBridge()
        self.decoder = VideoDecoder(on_frame=lambda arr, w, h: self._bridge.frame_ready.emit(arr, w, h))
        self.decoder.start()

        self.canvas = _VideoCanvas(
            interactive=(mode == "virtual_display"),
            on_touch=self._send_touch,
            on_scroll=self._send_scroll,
        )
        self.status_lbl = QLabel("Đang khởi động luồng phụ...")
        self.status_lbl.setWordWrap(True)

        bar = QHBoxLayout()
        if mode == "virtual_display":
            back_btn = QPushButton("◁ Quay lại")
            back_btn.clicked.connect(lambda: self._send_ctrl(ScrcpyControlSerializer.back_or_screen_on()))
            home_btn = QPushButton("○ Home")
            home_btn.clicked.connect(lambda: self._send_ctrl(ScrcpyControlSerializer.press_named_key("home")))
            bar.addWidget(back_btn)
            bar.addWidget(home_btn)
        else:
            self.switch_btn = QPushButton(t("Đổi camera trước / sau"))
            self.switch_btn.clicked.connect(self._switch_camera)
            bar.addWidget(self.switch_btn)
            turn_btn = QPushButton(t("Xoay hình"))
            turn_btn.clicked.connect(self._turn_picture)
            bar.addWidget(turn_btn)

        shot_btn = QPushButton(t("Chụp ảnh"))
        shot_btn.clicked.connect(self.save_snapshot)
        bar.addStretch(1)
        bar.addWidget(shot_btn)

        root = QVBoxLayout(self)
        root.setSpacing(6)
        root.addLayout(bar)
        root.addWidget(self.canvas, 1)
        root.addWidget(self.status_lbl)

        self._bridge.frame_ready.connect(self._on_frame)
        self._bridge.status.connect(self.status_lbl.setText)

        self._start_stream()

    def _turn_picture(self) -> None:
        self._turns = (self._turns + 1) % 4

    def _turned(self, arr: np.ndarray) -> np.ndarray:
        return np.ascontiguousarray(np.rot90(arr, -self._turns)) if self._turns else arr

    def _on_frame(self, arr: np.ndarray | None, w: int, h: int) -> None:
        if arr is not None and self._turns:
            arr = self._turned(arr)
            h, w = arr.shape[:2]
        self.canvas.set_frame(arr, w, h)
        if w > 0 and h > 0:
            self.status_lbl.setText(f"Đang phát {w}×{h} • {self.serial}")

    def _start_stream(self) -> None:
        if self._closed:
            return
        is_cam = self.mode == "camera"
        sess = ScrcpySession(
            adb=self.adb,
            serial=self.serial,
            max_size=self.max_size,
            max_fps=self.max_fps,
            bitrate_bps=self.bitrate_bps,
            enable_audio=False,
            enable_control=not is_cam,
            video_source="camera" if is_cam else "display",
            new_display=None if is_cam else self.display_spec,
            start_app="" if is_cam else self.start_app,
            camera_facing=self.camera_facing if is_cam else "",
            on_video=lambda data, is_cfg, _w, _h: self.decoder.submit(data, is_config=is_cfg),
            on_disconnected=lambda reason: self._bridge.status.emit(f"Đã dừng luồng ({reason})") if not self._closed else None,
        )
        self.session = sess

        async def _boot() -> None:
            try:
                await sess.start()
                if not self._closed:
                    label = f"camera {self.camera_facing}" if is_cam else "màn hình phụ"
                    self._bridge.status.emit(f"Đang kết nối {label}...")
            except Exception as exc:
                if not self._closed:
                    self._bridge.status.emit(f"Không mở được luồng: {exc}")
                await sess.close("start_failed")

        self._submit(_boot())

    def _switch_camera(self) -> None:
        self.camera_facing = "front" if self.camera_facing == "back" else "back"
        prev, self.session = self.session, None
        self.decoder.reset()
        self.status_lbl.setText(f"Đang chuyển sang camera {self.camera_facing}...")

        async def _restart() -> None:
            if prev is not None:
                prev.on_disconnected = None
                await prev.close("switch_camera")
            self._start_stream()

        self._submit(_restart())

    def _send_ctrl(self, raw: bytes) -> None:
        if self.session is not None and raw:
            self._submit(self.session.send_control_bytes(raw))

    def _send_touch(self, action: int, nx: float, ny: float, src_w: int, src_h: int) -> None:
        px = max(0, min(src_w - 1, int(round(nx * src_w))))
        py = max(0, min(src_h - 1, int(round(ny * src_h))))
        self._send_ctrl(ScrcpyControlSerializer.inject_touch(action, px, py, src_w, src_h))

    def _send_scroll(self, nx: float, ny: float, src_w: int, src_h: int, dx: float, dy: float) -> None:
        px = max(0, min(src_w - 1, int(round(nx * src_w))))
        py = max(0, min(src_h - 1, int(round(ny * src_h))))
        self._send_ctrl(ScrcpyControlSerializer.inject_scroll(px, py, src_w, src_h, hscroll=dx, vscroll=dy))

    def save_snapshot(self) -> Path | None:
        frame = self.decoder.last_frame
        if frame is None:
            self.status_lbl.setText("Chưa có khung hình để chụp.")
            return None
        pics_dir, _ = default_media_dirs()
        prefix = "PocketDeck-Camera" if self.mode == "camera" else "PocketDeck-Display"
        out = pics_dir / f"{prefix} {time.strftime('%Y-%m-%d %H-%M-%S')}.png"
        if self._turns:
            frame = av.VideoFrame.from_ndarray(self._turned(frame.to_ndarray(format="rgb24")), format="rgb24")
        save_frame_png(frame, out)
        self.status_lbl.setText(f"Đã lưu ảnh: {out.name}")
        return out

    def closeEvent(self, event) -> None:  # noqa: N802
        self._closed = True
        sess, self.session = self.session, None
        if sess is not None:
            sess.on_disconnected = None
            with contextlib.suppress(Exception):
                self._submit(sess.close("window_closed"))
        self.decoder.stop()
        super().closeEvent(event)
