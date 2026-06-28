import math

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QSlider, QToolButton, QFileDialog,
)
from PyQt6.QtCore import Qt

from constants import ZOOM_MAX
from models import PtbItem, last_photo_dir, remember_photo_dir
from ui.helpers import btn_style
from ui.strip_canvas import StripCanvas


class StripEditor(QWidget):
    """Reusable editor: canvas + background picker + per-slot zoom/replace/reset."""

    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)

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
        hint = QLabel("Bấm vào một ô để chọn · Kéo để di chuyển · Ctrl+lăn chuột để zoom")
        hint.setStyleSheet("color:#777; font-size:11px;")
        bg_row.addWidget(hint)
        bg_row.addStretch()
        v.addLayout(bg_row)
        self._set_bg("#000000")

        # per-slot controls row
        row = QHBoxLayout()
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

        v.addLayout(row)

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
