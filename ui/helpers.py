import os

from PyQt6.QtWidgets import (
    QToolButton, QDialog, QVBoxLayout, QHBoxLayout, QLabel, QWidget, QPushButton,
)
from PyQt6.QtCore import Qt, QSize
from PyQt6.QtGui import QPixmap, QPainter, QColor, QIcon, QImage, QImageReader


def unique_path(path: str) -> str:
    """Return `path` if free, else insert _1, _2, ... before the extension so
    an existing file is never overwritten. e.g. a.png → a_1.png → a_2.png."""
    if not os.path.exists(path):
        return path
    base, ext = os.path.splitext(path)
    i = 1
    while True:
        cand = f"{base}_{i}{ext}"
        if not os.path.exists(cand):
            return cand
        i += 1


def btn_style(color: str) -> str:
    return (
        f"QPushButton {{ background:{color}; color:white; border:none;"
        f"padding:6px 16px; border-radius:5px; font-size:13px; font-weight:bold; }}"
        f"QPushButton:hover {{ background:{color}dd; }}"
        f"QPushButton:pressed {{ background:{color}88; }}"
        f"QPushButton:disabled {{ background:#444; color:#888; }}"
    )


def line_edit_style() -> str:
    return (
        "QLineEdit { background:#3a3a3a; color:white; border:1px solid #555;"
        "padding:5px 8px; border-radius:4px; }"
        "QLineEdit:focus { border-color:#0078d4; }"
    )


def combo_style(bg: str = "#3a3a3a", fg: str = "white", border: str = "#555",
                padding: str = "4px 8px", font_size: str | None = None) -> str:
    """Shared QComboBox QSS. Defaults match the toolbars; FrameManager's lighter
    layout combo passes its own bg/fg/border."""
    fs = f" font-size:{font_size};" if font_size else ""
    return (
        f"QComboBox {{ background:{bg}; color:{fg}; border:1px solid {border};"
        f"padding:{padding}; border-radius:4px;{fs} }}"
        f"QComboBox QAbstractItemView {{ background:{bg}; color:{fg}; }}"
    )


def make_checkerboard(w: int, h: int) -> QPixmap:
    bg = QPixmap(w, h)
    bg.fill(Qt.GlobalColor.white)
    p = QPainter(bg)
    checker = QColor(210, 210, 210)
    s = 8
    for row in range(0, h, s * 2):
        for col in range(0, w, s * 2):
            p.fillRect(col, row, s, s, checker)
            p.fillRect(col + s, row + s, s, s, checker)
    p.end()
    return bg


def info_button(on_click, tooltip: str = "Hướng dẫn phím tắt") -> QToolButton:
    """The circular ℹ help button used by StripEditor and FrameManager."""
    b = QToolButton()
    b.setText("ℹ")
    b.setFixedSize(26, 26)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setToolTip(tooltip)
    b.setStyleSheet(
        "QToolButton { background:#3a3a3a; color:#aaa; border:1px solid #555;"
        "border-radius:13px; font-size:14px; font-weight:bold; }"
        "QToolButton:hover { background:#0078d4; color:white; border-color:#0078d4; }"
    )
    b.clicked.connect(on_click)
    return b


def show_shortcuts_dialog(parent, sections, width: int = 480):
    """Modal keyboard-shortcut guide. `sections` is a list of
    (title, [(key, description), ...]) — caller supplies only the content."""
    dlg = QDialog(parent)
    dlg.setWindowTitle("Hướng dẫn phím tắt")
    dlg.setFixedWidth(width)
    dlg.setStyleSheet(
        "QDialog { background:#1e1e1e; }"
        "QLabel { color:#ddd; font-family:'Segoe UI',Arial; }"
    )
    v = QVBoxLayout(dlg)
    v.setSpacing(4)
    v.setContentsMargins(20, 16, 20, 16)

    for title, rows in sections:
        lbl = QLabel(title)
        lbl.setStyleSheet("color:#0078d4; font-weight:bold; font-size:12px;"
                          "margin-top:10px; margin-bottom:2px;")
        v.addWidget(lbl)
        for key, desc in rows:
            h = QHBoxLayout()
            h.setSpacing(12)
            k = QLabel(key)
            k.setFixedWidth(200)
            k.setStyleSheet(
                "background:#2d2d2d; color:#fff; border:1px solid #555;"
                "border-radius:4px; padding:3px 8px; font-family:Consolas,monospace;"
                "font-size:12px;"
            )
            k.setAlignment(Qt.AlignmentFlag.AlignCenter)
            d = QLabel(desc)
            d.setStyleSheet("color:#ccc; font-size:12px;")
            h.addWidget(k)
            h.addWidget(d, stretch=1)
            w = QWidget()
            w.setLayout(h)
            v.addWidget(w)

    btn = QPushButton("Đóng")
    btn.setFixedWidth(90)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    btn.setStyleSheet(
        "QPushButton { background:#3a3a3a; color:#ccc; border:none;"
        "border-radius:5px; padding:6px 16px; }"
        "QPushButton:hover { background:#0078d4; color:white; }"
    )
    btn.clicked.connect(dlg.accept)
    h_close = QHBoxLayout()
    h_close.addStretch()
    h_close.addWidget(btn)
    v.addSpacing(8)
    v.addLayout(h_close)
    dlg.exec()


def photo_thumb(path: str, size: int = 72) -> QIcon | None:
    """Thumbnail QIcon. Giải mã Ở KÍCH THƯỚC THU NHỎ (QImageReader.setScaledSize) nên
    nhanh hơn nhiều với ảnh điện thoại nhiều MP, + tự xoay theo EXIF."""
    rdr = QImageReader(path)
    rdr.setAutoTransform(True)          # tôn trọng hướng EXIF (ảnh dọc không bị nằm ngang)
    osz = rdr.size()
    if osz.isValid() and (osz.width() > size or osz.height() > size):
        rdr.setScaledSize(osz.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio))
    img = rdr.read()
    if img.isNull():
        return None
    return QIcon(QPixmap.fromImage(img))
