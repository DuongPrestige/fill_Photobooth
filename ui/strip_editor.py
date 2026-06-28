import math

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QSlider, QToolButton, QFileDialog, QComboBox, QDialog,
)
from PyQt6.QtCore import Qt

from constants import ZOOM_MAX, ACCENT
from models import PtbItem, last_photo_dir, remember_photo_dir
from ui.helpers import btn_style
from ui.strip_canvas import StripCanvas
from ui.region_edit import _SHAPE_ITEMS


class StripEditor(QWidget):
    """Reusable editor: canvas + background picker + per-slot zoom/replace/reset."""

    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)

        # mode toggle: photo editing vs region editing
        mode_row = QHBoxLayout()
        self.btn_mode_photo = QPushButton("🖼 Sửa ảnh")
        self.btn_mode_region = QPushButton("🎨 Sửa vùng")
        for b in (self.btn_mode_photo, self.btn_mode_region):
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFixedHeight(30)
        self.btn_mode_photo.clicked.connect(lambda: self._set_mode(False))
        self.btn_mode_region.clicked.connect(lambda: self._set_mode(True))
        mode_row.addWidget(self.btn_mode_photo)
        mode_row.addWidget(self.btn_mode_region)
        mode_row.addStretch()
        v.addLayout(mode_row)

        self.canvas = StripCanvas()
        self.canvas.slotSelected.connect(self._on_slot_selected)
        v.addWidget(self.canvas, stretch=1)

        # background color picker row
        bg_row = QHBoxLayout()
        bg_lbl = QLabel("Nền xem trước:")
        bg_lbl.setStyleSheet("color:#aaa; font-size:11px;")
        bg_row.addWidget(bg_lbl)
        self._bg_swatches = []
        for color, tip in [("#000000", "Đen"), ("#808080", "Xám"), ("#ffffff", "Trắng")]:
            b = QToolButton()
            b.setFixedSize(24, 24)
            b.setToolTip(f"Nền {tip}")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _, c=color: self._set_bg(c))
            self._bg_swatches.append((b, color))
            bg_row.addWidget(b)
        bg_row.addStretch()
        btn_info = QToolButton()
        btn_info.setText("ℹ")
        btn_info.setFixedSize(26, 26)
        btn_info.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_info.setToolTip("Hướng dẫn phím tắt")
        btn_info.setStyleSheet(
            "QToolButton { background:#3a3a3a; color:#aaa; border:1px solid #555;"
            "border-radius:13px; font-size:14px; font-weight:bold; }"
            "QToolButton:hover { background:#0078d4; color:white; border-color:#0078d4; }"
        )
        btn_info.clicked.connect(self._show_shortcuts)
        bg_row.addWidget(btn_info)
        v.addLayout(bg_row)
        self._set_bg("#000000")

        # ── per-slot photo controls (photo mode) ──────────────────────────────
        self.photo_bar = QWidget()
        row = QHBoxLayout(self.photo_bar)
        row.setContentsMargins(0, 0, 0, 0)
        self.lbl_slot = QLabel("Chưa chọn ô")
        self.lbl_slot.setStyleSheet("color:#ccc; font-weight:bold;")
        self.lbl_slot.setFixedWidth(110)
        row.addWidget(self.lbl_slot)

        row.addWidget(QLabel("Zoom:"))
        self.zoom = QSlider(Qt.Orientation.Horizontal)
        self.zoom.setRange(0, 200)
        self.zoom.setValue(100)
        self.zoom.setEnabled(False)
        self.zoom.valueChanged.connect(self._on_zoom)
        self.zoom.setStyleSheet(
            "QSlider::groove:horizontal { height:4px; background:#444; border-radius:2px; }"
            "QSlider::handle:horizontal { width:14px; height:14px; margin:-5px 0;"
            "background:#0078d4; border-radius:7px; }"
        )
        row.addWidget(self.zoom, stretch=1)

        self.btn_replace = QPushButton("Đổi ảnh ô này")
        self.btn_replace.setEnabled(False)
        self.btn_replace.clicked.connect(self._replace_slot)
        self.btn_replace.setStyleSheet(btn_style("#555"))
        row.addWidget(self.btn_replace)

        self.btn_reset = QPushButton("↺ Reset ô")
        self.btn_reset.setEnabled(False)
        self.btn_reset.clicked.connect(self._reset_slot)
        self.btn_reset.setStyleSheet(btn_style("#555"))
        row.addWidget(self.btn_reset)
        v.addWidget(self.photo_bar)

        # ── region controls (region mode) ─────────────────────────────────────
        self.region_bar = QWidget()
        rrow = QHBoxLayout(self.region_bar)
        rrow.setContentsMargins(0, 0, 0, 0)
        rrow.addWidget(QLabel("Hình:"))
        self.shape_combo = QComboBox()
        for label, _ in _SHAPE_ITEMS:
            self.shape_combo.addItem(label)
        self.shape_combo.setFixedWidth(110)
        self.shape_combo.setStyleSheet(
            "QComboBox { background:#3a3a3a; color:white; border:1px solid #555;"
            "padding:4px 8px; border-radius:4px; }"
            "QComboBox QAbstractItemView { background:#3a3a3a; color:white; }"
        )
        rrow.addWidget(self.shape_combo)
        self.btn_add_region = QPushButton("➕ Thêm vùng")
        self.btn_add_region.clicked.connect(self._add_region)
        self.btn_add_region.setStyleSheet(btn_style(ACCENT))
        rrow.addWidget(self.btn_add_region)
        self.btn_del_region = QPushButton("🗑 Xóa vùng")
        self.btn_del_region.setEnabled(False)
        self.btn_del_region.clicked.connect(lambda: self.canvas.delete_selected())
        self.btn_del_region.setStyleSheet(btn_style("#555"))
        rrow.addWidget(self.btn_del_region)
        rrow.addStretch()
        rhint = QLabel("Kéo để tạo/di chuyển vùng · kéo ô vuông để chỉnh · "
                       "đa giác: bấm từng điểm, double-click để đóng · Delete để xóa")
        rhint.setStyleSheet("color:#777; font-size:11px;")
        rhint.setWordWrap(True)
        rrow.addWidget(rhint, stretch=1)
        v.addWidget(self.region_bar)

        self._set_mode(False)

    def _set_mode(self, region: bool):
        self.canvas.set_region_mode(region)
        self.photo_bar.setVisible(not region)
        self.region_bar.setVisible(region)
        on = ("QPushButton { background:#0078d4; color:white; border:none;"
              "border-radius:5px; font-weight:bold; padding:4px 12px; }")
        off = ("QPushButton { background:#3a3a3a; color:#bbb; border:none;"
               "border-radius:5px; padding:4px 12px; }"
               "QPushButton:hover { background:#454545; }")
        self.btn_mode_photo.setChecked(not region)
        self.btn_mode_region.setChecked(region)
        self.btn_mode_photo.setStyleSheet(on if not region else off)
        self.btn_mode_region.setStyleSheet(on if region else off)

    def _show_shortcuts(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Hướng dẫn phím tắt")
        dlg.setFixedWidth(480)
        dlg.setStyleSheet(
            "QDialog { background:#1e1e1e; }"
            "QLabel { color:#ddd; font-family:'Segoe UI',Arial; }"
        )
        v = QVBoxLayout(dlg)
        v.setSpacing(4)
        v.setContentsMargins(20, 16, 20, 16)

        def section(title):
            lbl = QLabel(title)
            lbl.setStyleSheet("color:#0078d4; font-weight:bold; font-size:12px;"
                              "margin-top:10px; margin-bottom:2px;")
            v.addWidget(lbl)

        def row(key, desc):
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

        section("🖼  Chỉnh ảnh trong ô")
        row("Bấm vào ô", "Chọn ô")
        row("Kéo chuột trái", "Di chuyển ảnh trong ô")
        row("Lăn chuột", "Zoom in / out ảnh trong ô")

        section("🔍  Điều hướng khung nhìn")
        row("Ctrl + Lăn chuột", "Zoom in / out toàn bộ strip (tâm = con trỏ)")
        row("Giữ Space + Kéo", "Di chuyển khung nhìn (pan)")
        row("Giữ chuột giữa + Kéo", "Di chuyển khung nhìn (pan)")
        row("Ctrl + Space", "Fit về vừa màn hình")

        section("🎨  Chế độ Sửa vùng")
        row("Kéo để vẽ", "Tạo vùng mới (rect / elip / sao)")
        row("Bấm từng điểm", "Thêm điểm đa giác")
        row("Double-click", "Đóng đa giác")
        row("Kéo vùng / handle", "Di chuyển / resize vùng")
        row("Delete", "Xóa vùng đang chọn")
        row("Escape", "Hủy đang vẽ")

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

    def _add_region(self):
        shape_type = _SHAPE_ITEMS[self.shape_combo.currentIndex()][1]
        self.canvas.start_add(shape_type)

    def _set_bg(self, color: str):
        self.canvas.set_bg(color)
        for b, c in self._bg_swatches:
            active = (c == color)
            border = "#0078d4" if active else "#555"
            width = 3 if active else 1
            b.setStyleSheet(
                f"QToolButton {{ background:{c}; border:{width}px solid {border};"
                f"border-radius:4px; }}"
                "QToolButton:hover { border-color:#88ccff; }"
            )

    def load_item(self, item: PtbItem):
        self.canvas.load_item(item)
        self._on_slot_selected(-1)

    def clear(self):
        self.canvas.clear()
        self._on_slot_selected(-1)

    def _on_slot_selected(self, idx: int):
        item = self.canvas.item
        has_photo = idx >= 0 and item is not None and item.slots[idx].path is not None
        self.btn_replace.setEnabled(idx >= 0 and item is not None)
        self.btn_reset.setEnabled(has_photo)
        self.zoom.setEnabled(has_photo)
        self.btn_del_region.setEnabled(idx >= 0 and item is not None)
        if idx < 0:
            self.lbl_slot.setText("Chưa chọn ô")
        else:
            self.lbl_slot.setText(f"Ô {idx + 1}" + ("" if has_photo else " (trống)"))
        if has_photo:
            self.zoom.blockSignals(True)
            zoom = item.slots[idx].zoom
            v = 200 * math.log2(zoom) / math.log2(ZOOM_MAX)
            self.zoom.setValue(int(max(0, min(200, v))))
            self.zoom.blockSignals(False)

    def _on_zoom(self, v: int):
        idx = self.canvas.selected
        item = self.canvas.item
        if idx < 0 or item is None or item.slots[idx].path is None:
            return
        item.slots[idx].zoom = 2 ** (v / 200.0 * math.log2(ZOOM_MAX))
        self.canvas.clamp_slot(idx)
        self.canvas._render()

    def _reset_slot(self):
        idx = self.canvas.selected
        if idx < 0:
            return
        self.canvas.item.slots[idx].reset_transform()
        self.canvas._render()
        self._on_slot_selected(idx)

    def _replace_slot(self):
        idx = self.canvas.selected
        if idx < 0:
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Chọn ảnh cho ô này", last_photo_dir(),
            "Ảnh (*.jpg *.jpeg *.png *.bmp *.webp *.tiff)"
        )
        if not path:
            return
        remember_photo_dir(path)
        s = self.canvas.item.slots[idx]
        s.path = path
        s.reset_transform()
        self.canvas.reload_slot_image(idx)
        self._on_slot_selected(idx)
