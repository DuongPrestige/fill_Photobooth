from PyQt6.QtWidgets import (
    QToolButton, QDialog, QVBoxLayout, QHBoxLayout, QLabel, QWidget, QPushButton,
    QMessageBox, QLineEdit,
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPixmap, QPainter, QColor, QIcon

import frame_utils as fu


# chống ghi đè file — cài đặt ở frame_utils (models cũng dùng), UI import từ đây như cũ
unique_path = fu.unique_path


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
    img = fu.load_image_bounded(path, size)
    if img is None:
        return None
    return QIcon(QPixmap.fromImage(img))


def ask_choice(parent, title: str, text: str, buttons: list[str],
               default: int = 0, icon=QMessageBox.Icon.Question) -> int:
    """Hộp thoại nhiều lựa chọn với nhãn nút tiếng Việt (QMessageBox chuẩn hiện
    Yes/No tiếng Anh). Trả chỉ số nút được bấm; đóng hộp thoại / Esc → -1.
    Nút cuối cùng được coi là "Hủy" (Esc)."""
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setText(text)
    box.setIcon(icon)
    btns = []
    for i, label in enumerate(buttons):
        role = (QMessageBox.ButtonRole.RejectRole if i == len(buttons) - 1 and len(buttons) > 1
                else QMessageBox.ButtonRole.AcceptRole)
        btns.append(box.addButton(label, role))
    if 0 <= default < len(btns):
        box.setDefaultButton(btns[default])
    if len(btns) > 1:
        box.setEscapeButton(btns[-1])
    box.exec()
    clicked = box.clickedButton()
    for i, b in enumerate(btns):
        if b is clicked:
            return i
    return -1


def ask_text(parent, title: str, label: str, text: str = "",
             ok_label: str = "Lưu") -> str | None:
    """Hộp nhập 1 dòng chữ (nút tiếng Việt). Trả chuỗi đã strip, hoặc None nếu Hủy/rỗng."""
    dlg = QDialog(parent)
    dlg.setWindowTitle(title)
    dlg.setMinimumWidth(380)
    v = QVBoxLayout(dlg)
    lbl = QLabel(label)
    lbl.setStyleSheet("color:#ddd;")
    v.addWidget(lbl)
    edit = QLineEdit(text)
    edit.setStyleSheet(line_edit_style())
    edit.selectAll()
    v.addWidget(edit)
    row = QHBoxLayout()
    row.addStretch()
    ok = QPushButton(ok_label)
    ok.setStyleSheet(btn_style("#0078d4"))
    ok.setDefault(True)
    cancel = QPushButton("Hủy")
    cancel.setStyleSheet(btn_style("#555"))
    ok.clicked.connect(dlg.accept)
    cancel.clicked.connect(dlg.reject)
    edit.textChanged.connect(lambda t: ok.setEnabled(bool(t.strip())))
    ok.setEnabled(bool(text.strip()))
    row.addWidget(ok)
    row.addWidget(cancel)
    v.addLayout(row)
    if dlg.exec() != QDialog.DialogCode.Accepted:
        return None
    return edit.text().strip() or None
