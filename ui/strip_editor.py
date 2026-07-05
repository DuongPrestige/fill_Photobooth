import math

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QSlider, QToolButton, QFileDialog, QComboBox, QDoubleSpinBox,
)
from PyQt6.QtCore import Qt

from constants import ZOOM_MAX, ACCENT
from models import PtbItem, last_photo_dir, remember_photo_dir
from ui.helpers import btn_style, combo_style, info_button, show_shortcuts_dialog
from ui.strip_canvas import StripCanvas
from ui.region_edit import _SHAPE_ITEMS


class StripEditor(QWidget):
    """Reusable editor: canvas + background picker + per-slot zoom/replace/reset."""

    def __init__(self, allow_region_edit: bool = True, default_bg: str = "#000000"):
        super().__init__()
        self.allow_region_edit = allow_region_edit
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
        if self.allow_region_edit:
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
        bg_row.addWidget(info_button(self._show_shortcuts))
        v.addLayout(bg_row)
        self._set_bg(default_bg)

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

        self.btn_rot_left = QPushButton("⟲")
        self.btn_rot_left.setToolTip("Xoay ảnh trái 90°")
        self.btn_rot_left.setFixedWidth(34)
        self.btn_rot_left.setEnabled(False)
        self.btn_rot_left.clicked.connect(lambda: self._rotate_slot(-90))
        self.btn_rot_left.setStyleSheet(btn_style("#555"))
        row.addWidget(self.btn_rot_left)

        self.btn_rot_right = QPushButton("⟳")
        self.btn_rot_right.setToolTip("Xoay ảnh phải 90°")
        self.btn_rot_right.setFixedWidth(34)
        self.btn_rot_right.setEnabled(False)
        self.btn_rot_right.clicked.connect(lambda: self._rotate_slot(90))
        self.btn_rot_right.setStyleSheet(btn_style("#555"))
        row.addWidget(self.btn_rot_right)

        row.addWidget(QLabel("Góc:"))
        self.rotation = QDoubleSpinBox()
        self.rotation.setRange(-180.0, 180.0)
        self.rotation.setDecimals(1)
        self.rotation.setSingleStep(1.0)
        self.rotation.setSuffix("°")
        self.rotation.setFixedWidth(82)
        self.rotation.setEnabled(False)
        self.rotation.valueChanged.connect(self._on_rotation)
        self.rotation.setStyleSheet(combo_style())
        row.addWidget(self.rotation)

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
        self.shape_combo.setStyleSheet(combo_style())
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
        if region and not self.allow_region_edit:
            region = False
        self.canvas.set_region_mode(region)
        self.photo_bar.setVisible(not region)
        self.region_bar.setVisible(region and self.allow_region_edit)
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
        show_shortcuts_dialog(self, [
            ("🖼  Chỉnh ảnh trong ô", [
                ("Bấm vào ô", "Chọn ô"),
                ("Kéo chuột trái", "Di chuyển ảnh trong ô"),
                ("Lăn chuột", "Zoom in / out ảnh trong ô"),
            ]),
            ("🔍  Điều hướng khung nhìn", [
                ("Ctrl + Lăn chuột", "Zoom in / out toàn bộ strip (tâm = con trỏ)"),
                ("Giữ Space + Kéo", "Di chuyển khung nhìn (pan)"),
                ("Giữ chuột giữa + Kéo", "Di chuyển khung nhìn (pan)"),
                ("Ctrl + Space", "Fit về vừa màn hình"),
            ]),
            ("🎨  Chế độ Sửa vùng", [
                ("Kéo để vẽ", "Tạo vùng mới (rect / elip / sao)"),
                ("Bấm từng điểm", "Thêm điểm đa giác"),
                ("Double-click", "Đóng đa giác"),
                ("Kéo vùng / handle", "Di chuyển / resize vùng"),
                ("Delete", "Xóa vùng đang chọn"),
                ("Escape", "Hủy đang vẽ"),
            ]),
        ])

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
        self.btn_rot_left.setEnabled(has_photo)
        self.btn_rot_right.setEnabled(has_photo)
        self.rotation.setEnabled(has_photo)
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
            self.rotation.blockSignals(True)
            self.rotation.setValue(item.slots[idx].rotation)
            self.rotation.blockSignals(False)
        else:
            self.rotation.blockSignals(True)
            self.rotation.setValue(0.0)
            self.rotation.blockSignals(False)

    def _on_zoom(self, v: int):
        idx = self.canvas.selected
        item = self.canvas.item
        if idx < 0 or item is None or item.slots[idx].path is None:
            return
        item.slots[idx].zoom = 2 ** (v / 200.0 * math.log2(ZOOM_MAX))
        self.canvas.clamp_slot(idx)
        self.canvas._render()

    @staticmethod
    def _norm_rotation(value: float) -> float:
        value = (value + 180.0) % 360.0 - 180.0
        return 180.0 if value == -180.0 else value

    def _set_slot_rotation(self, value: float):
        idx = self.canvas.selected
        item = self.canvas.item
        if idx < 0 or item is None or item.slots[idx].path is None:
            return
        s = item.slots[idx]
        s.rotation = self._norm_rotation(value)
        self.rotation.blockSignals(True)
        self.rotation.setValue(s.rotation)
        self.rotation.blockSignals(False)
        self.canvas.clamp_slot(idx)
        self.canvas._render()

    def _rotate_slot(self, delta: float):
        idx = self.canvas.selected
        item = self.canvas.item
        if idx < 0 or item is None or item.slots[idx].path is None:
            return
        self._set_slot_rotation(item.slots[idx].rotation + delta)

    def _on_rotation(self, value: float):
        self._set_slot_rotation(value)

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
