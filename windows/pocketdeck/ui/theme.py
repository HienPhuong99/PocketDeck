"""Minimal light UI theme, human-readable formatters, and crisp programmatic app icon."""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

# Three colors: paper, ink and one clay accent. The rest are tints of the first two.
PAPER = "#FAF9F5"
CARD = "#FFFFFF"
HOVER = "#F0EEE6"
LINE = "#E3E0D6"
MUTED = "#6E6B63"
INK = "#1F1E1B"
CLAY = "#B5532F"
CLAY_DARK = "#984526"

APP_QSS = """
QDialog, QMainWindow, QWidget#RootSurface {
    background-color: @PAPER;
    color: @INK;
    font-family: "Segoe UI";
    font-size: 13px;
}
QGroupBox {
    background-color: @CARD;
    border: 1px solid @LINE;
    border-radius: 12px;
    margin-top: 24px;
    padding: 12px;
    font-weight: 600;
    color: @INK;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 2px;
    top: 2px;
    color: @INK;
}
QLabel, QRadioButton, QCheckBox {
    color: @INK;
    font-weight: 400;
    background: transparent;
}
QLabel#MutedLabel {
    color: @MUTED;
    font-size: 12px;
}
QLabel#BigCode {
    font-family: "Consolas";
    font-size: 20px;
    font-weight: 700;
    background-color: @PAPER;
    border-radius: 8px;
    padding: 6px 10px;
}
QLineEdit, QComboBox, QSpinBox {
    background-color: @CARD;
    color: @INK;
    border: 1px solid @LINE;
    border-radius: 8px;
    padding: 6px 10px;
    font-weight: 400;
    selection-background-color: @CLAY;
    selection-color: @CARD;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {
    border: 1px solid @CLAY;
}
QComboBox::drop-down, QSpinBox::up-button, QSpinBox::down-button {
    border: none;
    background: transparent;
    width: 22px;
}
QComboBox::down-arrow, QSpinBox::down-arrow {
    image: url("@ASSETS/down.png");
    width: 12px;
    height: 12px;
}
QSpinBox::up-arrow {
    image: url("@ASSETS/up.png");
    width: 12px;
    height: 12px;
}
QCheckBox::indicator, QRadioButton::indicator {
    width: 14px;
    height: 14px;
    border: 1px solid #A8A498;
    border-radius: 4px;
    background-color: @CARD;
}
QRadioButton::indicator {
    border-radius: 7px;
}
QRadioButton::indicator:checked {
    border: 4px solid @CLAY;
    width: 8px;
    height: 8px;
}
QCheckBox::indicator:checked {
    border-color: @CLAY;
    background-color: @CLAY;
    image: url("@ASSETS/check.png");
}
QLineEdit:disabled {
    background-color: @PAPER;
    color: @MUTED;
}
QComboBox QAbstractItemView {
    background-color: @CARD;
    color: @INK;
    border: 1px solid @LINE;
    selection-background-color: @HOVER;
    selection-color: @INK;
}
QPushButton {
    background-color: @CARD;
    color: @INK;
    border: 1px solid @LINE;
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 600;
}
QPushButton:hover, QPushButton:pressed {
    background-color: @HOVER;
}
QPushButton:focus {
    border-color: @CLAY;
}
QPushButton:disabled {
    background-color: @PAPER;
    color: #A8A498;
}
QPushButton#PrimaryBtn {
    background-color: @CLAY;
    border-color: @CLAY;
    color: @CARD;
}
QPushButton#PrimaryBtn:hover, QPushButton#PrimaryBtn:pressed, QPushButton#PrimaryBtn:focus {
    background-color: @CLAYDARK;
    border-color: @CLAYDARK;
}
QPushButton#PrimaryBtn:disabled {
    background-color: @LINE;
    border-color: @LINE;
    color: @MUTED;
}
QPushButton#DangerBtn {
    color: @CLAY;
    border-color: @CLAY;
}
QTableWidget, QTreeWidget, QListWidget, QTextEdit {
    background-color: @CARD;
    alternate-background-color: @PAPER;
    color: @INK;
    border: 1px solid @LINE;
    border-radius: 8px;
    gridline-color: @HOVER;
    font-weight: 400;
    selection-background-color: @HOVER;
    selection-color: @INK;
}
QHeaderView::section {
    background-color: @CARD;
    color: @MUTED;
    border: none;
    border-bottom: 1px solid @LINE;
    padding: 6px 8px;
    font-weight: 400;
}
QTableCornerButton::section {
    background-color: @CARD;
    border: none;
}
QProgressBar {
    background-color: @HOVER;
    border: none;
    border-radius: 6px;
    text-align: center;
    color: @INK;
    height: 18px;
}
QProgressBar::chunk {
    background-color: #E9B8A3;
    border-radius: 6px;
}
QSplitter::handle {
    background: transparent;
}
QScrollBar:vertical {
    background: transparent;
    width: 10px;
}
QScrollBar:horizontal {
    background: transparent;
    height: 10px;
}
QScrollBar::handle {
    background: #CFCBBE;
    border-radius: 4px;
    min-height: 28px;
    min-width: 28px;
    margin: 1px;
}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {
    background: none;
    width: 0;
    height: 0;
}
QToolTip {
    background-color: @INK;
    color: @PAPER;
    border: none;
    padding: 4px 6px;
}
QMenu {
    background-color: @CARD;
    color: @INK;
    border: 1px solid @LINE;
    padding: 6px;
}
QMenu::item {
    padding: 7px 28px 7px 14px;
    border-radius: 6px;
}
QMenu::item:selected {
    background-color: @HOVER;
}
QMenu::item:disabled {
    color: @MUTED;
}
QMenu::separator {
    height: 1px;
    background: @LINE;
    margin: 5px 8px;
}
"""
_ASSETS = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2])) / "assets"
for _name, _hex in (("ASSETS", _ASSETS.as_posix()), ("CLAYDARK", CLAY_DARK), ("PAPER", PAPER), ("CARD", CARD), ("HOVER", HOVER), ("LINE", LINE), ("MUTED", MUTED), ("INK", INK), ("CLAY", CLAY)):
    APP_QSS = APP_QSS.replace("@" + _name, _hex)


def format_bytes(num_bytes: int | float) -> str:
    n = float(max(0, num_bytes))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024.0 or unit == "TB":
            return f"{int(n)} B" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024.0
    return f"{n:.1f} TB"


def format_speed(bps: float) -> str:
    if bps <= 0:
        return "—"
    return f"{format_bytes(bps)}/s"


def format_eta(seconds: float | None) -> str:
    if seconds is None:
        return "—"
    s = max(0, int(round(seconds)))
    m, sec = divmod(s, 60)
    h, m = divmod(m, 60)
    if h > 0:
        return f"{h:d}:{m:02d}:{sec:02d}"
    return f"{m:02d}:{sec:02d}"


def make_app_pixmap(size: int = 128) -> QPixmap:
    """Render a crisp geometric PocketDeck icon (paper card, ink phone, clay arrows)."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    pad = size * 0.06
    bg_rect = QRectF(pad, pad, size - 2 * pad, size - 2 * pad)
    bg_path = QPainterPath()
    bg_path.addRoundedRect(bg_rect, size * 0.22, size * 0.22)
    p.fillPath(bg_path, QColor(PAPER))
    p.setPen(QPen(QColor(LINE), max(1.0, size * 0.012)))
    p.drawPath(bg_path)

    # Phone silhouette
    pw, ph = size * 0.40, size * 0.66
    phone_rect = QRectF((size - pw) / 2.0, (size - ph) / 2.0, pw, ph)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(INK), max(1.6, size * 0.05)))
    p.drawRoundedRect(phone_rect, size * 0.08, size * 0.08)

    # Two arrows, one each way
    p.setPen(QPen(QColor(CLAY), max(1.4, size * 0.045), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    c, half, tip = size / 2.0, size * 0.10, size * 0.05
    for y, d in ((c - size * 0.07, 1), (c + size * 0.07, -1)):
        p.drawLine(QPointF(c - half, y), QPointF(c + half, y))
        p.drawLine(QPointF(c + d * half, y), QPointF(c + d * (half - tip), y - tip))
        p.drawLine(QPointF(c + d * half, y), QPointF(c + d * (half - tip), y + tip))

    p.end()
    return pm


def make_app_icon() -> QIcon:
    icon = QIcon()
    for sz in (16, 32, 48, 64, 128, 256):
        icon.addPixmap(make_app_pixmap(sz))
    return icon


def save_app_ico(dest: Path) -> Path:
    """Save multi-size .ico file using Pillow from rendered QPixmap."""
    from PIL import Image

    dest.parent.mkdir(parents=True, exist_ok=True)
    pm = make_app_pixmap(256)
    qimg = pm.toImage().convertToFormat(pm.toImage().Format.Format_RGBA8888)
    ptr = qimg.constBits()
    raw = bytes(ptr)
    img = Image.frombytes("RGBA", (qimg.width(), qimg.height()), raw)
    img.save(dest, format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return dest
