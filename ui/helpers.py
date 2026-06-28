from PyQt6.QtWidgets import QToolButton
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPixmap, QPainter, QColor, QIcon, QImage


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


def photo_thumb(path: str, size: int = 72) -> QIcon | None:
    img = QImage(path)
    if img.isNull():
        return None
    pm = QPixmap.fromImage(img).scaled(
        size, size,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    return QIcon(pm)
