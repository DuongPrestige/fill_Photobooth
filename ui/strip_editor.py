import math

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QSlider, QToolButton, QFileDialog, QComboBox, QDoubleSpinBox, QFrame,
    QSpinBox, QScrollArea,
)
from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QShortcut, QKeySequence

from constants import ZOOM_MAX, ACCENT, IMAGE_FILE_FILTER
from models import PtbItem, last_photo_dir, remember_photo_dir, assign_paths, is_readable_image
from ui.helpers import btn_style, combo_style, info_button, show_shortcuts_dialog
from ui.strip_canvas import StripCanvas
from ui.region_edit import _SHAPE_ITEMS
from ui.enhance_panel import EnhancePanel
from ui.file_drop import paths_from_clipboard, skipped_text


_SLIDER_QSS = (
    "QSlider::groove:horizontal { height:4px; background:#444; border-radius:2px; }"
    "QSlider::handle:horizontal { width:14px; height:14px; margin:-5px 0;"
    "background:#0078d4; border-radius:7px; }"
)


_PANEL_W = 360

# (thuộc tính Slot, nhãn, tooltip) — thêm thanh chỉnh màu mới: thêm 1 dòng ở đây,
# 1 field trong models.Slot và xử lý trong frame_utils.adjust_photo.
_ADJUSTMENTS = (
    ("brightness", "Độ sáng", "Độ sáng ảnh trong ô (-100 tối … +100 sáng)"),
    ("saturation", "Độ bão hòa", "Độ đậm màu (-100 đen trắng … +100 rực rỡ)"),
)


class _StepSlider(QSlider):
    """Slider whose mouse wheel moves exactly 1 per notch; double-click resets to 0."""

    def __init__(self, *a):
        super().__init__(*a)
        self._wheel_acc = 0

    def wheelEvent(self, ev):
        self._wheel_acc += ev.angleDelta().y() or ev.angleDelta().x()
        steps = int(self._wheel_acc / 120)      # 1 nấc = 120 (touchpad cộng dồn)
        if steps:
            self._wheel_acc -= steps * 120
            self.setValue(self.value() + steps)
        ev.accept()

    def mouseDoubleClickEvent(self, ev):
        self.setValue(0)
        ev.accept()


def _section(title: str) -> QLabel:
    lbl = QLabel(title.upper())
    lbl.setStyleSheet("color:#9a9a9a; font-size:13px; font-weight:bold;"
                      "border:none; border-top:1px solid #3a3a3a; padding-top:8px; margin-top:4px;"
                      "background:transparent;")
    return lbl


class StripEditor(QWidget):
    """Reusable editor: canvas + background picker + per-slot zoom/replace/reset.

    Đưa ảnh vào ô (dùng chung mọi mode): kéo thả file / dải ảnh vào ô, Ctrl+V dán,
    "Đổi ảnh ô này", double-click ô trống → đều đi qua `place_photos()`.
    """
    photosChanged = pyqtSignal()        # ảnh trong các ô đổi (đặt / dán / đổi chỗ)
    photosPlaced = pyqtSignal(list)     # đường dẫn ảnh VỪA đặt vào ô (thả / dán / chọn file)
    leftoverPhotos = pyqtSignal(list)   # ảnh thả/dán thừa vì hết ô trống
    slotEdited = pyqtSignal()           # khung cắt của ô đổi (kéo / zoom / xoay / đặt lại)

    def __init__(self, allow_region_edit: bool = True, default_bg: str = "#000000",
                 focus_on_click: bool = False, accept_drops: bool = True):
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

        # body: [canvas + nền + thanh vùng] | [bảng công cụ ảnh bên phải]
        body = QHBoxLayout()
        body.setSpacing(10)
        v.addLayout(body, stretch=1)
        left = QVBoxLayout()
        left.setSpacing(8)
        body.addLayout(left, stretch=1)
        self._left = left

        self.canvas = StripCanvas()
        self.canvas.slotSelected.connect(self._on_slot_selected)
        self.canvas.focus_on_click = focus_on_click
        self.canvas.focusChanged.connect(self._on_focus_changed)
        self.canvas.accept_photo_drops = accept_drops
        self.canvas.photosDropped.connect(self._on_photos_dropped)
        self.canvas.slotSwapRequested.connect(self._on_swap_requested)
        self.canvas.slotActivated.connect(self._on_slot_activated)
        self.canvas.slotEdited.connect(lambda _i: self.slotEdited.emit())
        left.addWidget(self.canvas, stretch=1)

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
        self.notice = QLabel("")
        self.notice.setStyleSheet("color:#f0b429; font-size:12px;")
        self._notice_token = 0
        bg_row.addWidget(self.notice, stretch=1)
        bg_row.addWidget(info_button(self._show_shortcuts))
        left.addLayout(bg_row)
        self._set_bg(default_bg)

        # ── per-slot photo controls: thanh bên phải (photo mode) ──────────────
        self.photo_bar = QFrame()
        self.photo_bar.setObjectName("photoPanel")
        self.photo_bar.setStyleSheet(
            "#photoPanel { background:#262626; border:1px solid #3a3a3a; border-radius:6px; }"
            "#photoPanel QLabel { color:#ddd; background:transparent; font-size:15px; }"
            "#photoPanel QPushButton { font-size:15px; min-height:28px; }"
            "#photoPanel QSpinBox, #photoPanel QDoubleSpinBox { font-size:15px; min-height:26px; }"
            "#photoPanel QCheckBox { font-size:15px; color:#ddd; }"
        )
        pv = QVBoxLayout(self.photo_bar)
        pv.setContentsMargins(16, 14, 16, 14)
        pv.setSpacing(10)
        # cuộn dọc khi màn hình thấp (thanh có nhiều mục)
        self.photo_scroll = QScrollArea()
        self.photo_scroll.setWidget(self.photo_bar)
        self.photo_scroll.setWidgetResizable(True)
        self.photo_scroll.setFixedWidth(_PANEL_W + 18)   # + thanh cuộn dọc
        self.photo_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.photo_scroll.setStyleSheet("QScrollArea { border:none; background:transparent; }")
        body.addWidget(self.photo_scroll)

        self.lbl_slot = QLabel("Chưa chọn ô")
        self.lbl_slot.setStyleSheet("color:#fff; font-weight:bold; font-size:18px;")
        pv.addWidget(self.lbl_slot)
        hint = QLabel("Bấm vào một ô trên tờ để chỉnh ảnh trong ô đó."
                      + (" Chuột phải vào ô để phóng to xem màu." if focus_on_click else "")
                      + (" Kéo ảnh vào ô hoặc Ctrl+V để dán." if accept_drops else ""))
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#999; font-size:13px;")
        pv.addWidget(hint)
        self.btn_focus = QPushButton("⤢ Xem cả tờ")
        self.btn_focus.setToolTip("Thoát phóng to, xem lại cả tờ (Esc)")
        self.btn_focus.setStyleSheet(btn_style("#555"))
        self.btn_focus.clicked.connect(self._toggle_focus)
        self.btn_focus.setVisible(False)
        pv.addWidget(self.btn_focus)

        # Khung hình
        pv.addWidget(_section("Khung hình"))
        pv.addWidget(QLabel("Zoom"))
        self.zoom = QSlider(Qt.Orientation.Horizontal)
        self.zoom.setRange(0, 200)
        self.zoom.setValue(100)
        self.zoom.setEnabled(False)
        self.zoom.valueChanged.connect(self._on_zoom)
        self.zoom.setStyleSheet(_SLIDER_QSS)
        pv.addWidget(self.zoom)

        rot_row = QHBoxLayout()
        self.btn_rot_left = QPushButton("↺ Trái 90°")
        self.btn_rot_left.setToolTip("Xoay ảnh trái 90° (phím Q · Shift+Q: 1°)")
        self.btn_rot_left.clicked.connect(lambda: self._rotate_slot(-90))
        self.btn_rot_right = QPushButton("↻ Phải 90°")
        self.btn_rot_right.setToolTip("Xoay ảnh phải 90° (phím E · Shift+E: 1°)")
        self.btn_rot_right.clicked.connect(lambda: self._rotate_slot(90))
        for btn in (self.btn_rot_left, self.btn_rot_right):
            btn.setEnabled(False)
            btn.setStyleSheet(btn_style("#555"))
            rot_row.addWidget(btn)
        pv.addLayout(rot_row)

        ang_row = QHBoxLayout()
        ang_row.addWidget(QLabel("Góc xoay"))
        self.rotation = QDoubleSpinBox()
        self.rotation.setRange(-180.0, 180.0)
        self.rotation.setDecimals(1)
        self.rotation.setSingleStep(1.0)
        self.rotation.setSuffix("°")
        self.rotation.setFixedWidth(90)
        self.rotation.setEnabled(False)
        self.rotation.valueChanged.connect(self._on_rotation)
        self.rotation.setStyleSheet(combo_style())
        ang_row.addStretch()
        ang_row.addWidget(self.rotation)
        pv.addLayout(ang_row)

        # Màu sắc (độ sáng / bão hòa) — mỗi thanh map 1 thuộc tính của Slot
        pv.addWidget(_section("Màu sắc"))
        self._adjusters: dict[str, tuple[QSlider, QSpinBox]] = {}
        for attr, title, tip in _ADJUSTMENTS:
            pv.addLayout(self._make_adjuster(attr, title, tip))

        self.btn_adjust_all = QPushButton("☀ Áp dụng màu cho cả tờ")
        self.btn_adjust_all.setToolTip(
            "Dùng độ sáng + độ bão hòa của ô đang chọn cho TẤT CẢ ảnh trên tờ/strip này")
        self.btn_adjust_all.setEnabled(False)
        self.btn_adjust_all.clicked.connect(self._apply_adjust_all)
        self.btn_adjust_all.setStyleSheet(btn_style(ACCENT))
        pv.addWidget(self.btn_adjust_all)

        # Làm nét AI (Real-ESRGAN local)
        pv.addWidget(_section("Làm nét (AI)"))
        self.enhance_panel = EnhancePanel(self.canvas)
        pv.addWidget(self.enhance_panel)

        # Ảnh
        pv.addWidget(_section("Ảnh"))
        self.btn_replace = QPushButton("Đổi ảnh ô này")
        self.btn_replace.setEnabled(False)
        self.btn_replace.clicked.connect(self._replace_slot)
        self.btn_replace.setStyleSheet(btn_style("#555"))
        pv.addWidget(self.btn_replace)

        self.btn_reset = QPushButton("↺ Reset ô")
        self.btn_reset.setToolTip("Đưa zoom, vị trí, góc xoay, độ sáng, bão hòa của ô về mặc định")
        self.btn_reset.setEnabled(False)
        self.btn_reset.clicked.connect(self._reset_slot)
        self.btn_reset.setStyleSheet(btn_style("#555"))
        pv.addWidget(self.btn_reset)
        pv.addStretch()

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
        left.addWidget(self.region_bar)

        # phím tắt xoay — chỉ hoạt động khi editor này đang hiển thị / có focus
        for key, delta in (("Q", -90), ("E", 90), ("Shift+Q", -1), ("Shift+E", 1)):
            sc = QShortcut(QKeySequence(key), self)
            sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            sc.activated.connect(lambda d=delta: self._rotate_shortcut(d))
        if accept_drops:
            # ô nhập số đang có con trỏ sẽ tự nhận Ctrl+V (dán chữ) trước shortcut này
            sc = QShortcut(QKeySequence.StandardKey.Paste, self)
            sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            sc.activated.connect(self.paste_photos)

        self._set_mode(False)

    def _rotate_shortcut(self, delta: float):
        if not self.canvas._region_mode:
            self._rotate_slot(delta)

    def _toggle_focus(self):
        self.canvas.set_focus(-1 if self.canvas.focused >= 0 else self.canvas.selected)

    def _on_focus_changed(self, idx: int):
        self.btn_focus.setVisible(idx >= 0)
        self.canvas.setFocus()

    def _set_mode(self, region: bool):
        if region and not self.allow_region_edit:
            region = False
        self.canvas.set_region_mode(region)
        self.photo_scroll.setVisible(not region)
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
                ("Q / E", "Xoay ảnh trái / phải 90°"),
                ("Shift + Q / Shift + E", "Xoay tinh trái / phải 1°"),
                ("Double-click thanh màu", "Đưa độ sáng / bão hòa về 0"),
            ]),
            ("📥  Đưa ảnh vào ô", [
                ("Kéo ảnh vào ô", "Từ Explorer / dải ảnh bên trái (nhiều ảnh: điền tiếp ô trống)"),
                ("Ctrl + V", "Dán ảnh / file ảnh đã copy vào ô đang chọn"),
                ("Double-click ô trống", "Chọn ảnh cho ô"),
                ("Alt + Kéo ảnh sang ô khác", "Đổi chỗ 2 ảnh (giữ nguyên chỉnh sửa)"),
            ]),
            ("🔍  Phóng to ô (Ghép ảnh bo góc)", [
                ("Chuột phải vào ô", "Phóng to ô lấp đầy khung nhìn, đúng tỉ lệ in"),
                ("← / →", "Sang ô trước / sau"),
                ("Esc / chuột phải / bấm ra ngoài ô", "Xem lại cả tờ"),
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
        self.enhance_panel.on_item_loaded()

    def clear(self):
        self.canvas.clear()
        self._on_slot_selected(-1)

    def _on_slot_selected(self, idx: int):
        item = self.canvas.item
        has_photo = idx >= 0 and item is not None and item.slots[idx].path is not None
        self.btn_replace.setEnabled(idx >= 0 and item is not None)
        self.btn_replace.setText("Đổi ảnh ô này" if has_photo or idx < 0 else "Chọn ảnh cho ô này")
        self.btn_reset.setEnabled(has_photo)
        self.zoom.setEnabled(has_photo)
        self.btn_rot_left.setEnabled(has_photo)
        self.btn_rot_right.setEnabled(has_photo)
        self.rotation.setEnabled(has_photo)
        for slider, val in self._adjusters.values():
            slider.setEnabled(has_photo)
            val.setEnabled(has_photo)
        self.btn_adjust_all.setEnabled(has_photo)
        self.enhance_panel.on_slot_selected(idx)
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
            for attr in self._adjusters:
                self._show_adjust(attr, getattr(item.slots[idx], attr))
        else:
            self.rotation.blockSignals(True)
            self.rotation.setValue(0.0)
            self.rotation.blockSignals(False)
            for attr in self._adjusters:
                self._show_adjust(attr, 0)

    # ── thanh chỉnh màu (độ sáng / bão hòa) ───────────────────────────────────
    def _make_adjuster(self, attr: str, title: str, tip: str) -> QVBoxLayout:
        box = QVBoxLayout()
        box.setSpacing(2)
        head = QHBoxLayout()
        head.addWidget(QLabel(title))
        head.addStretch()
        val = QSpinBox()
        val.setRange(-100, 100)
        val.setFixedWidth(72)
        val.setEnabled(False)
        val.setToolTip("Gõ số (-100 … 100) rồi Enter, hoặc lăn chuột để tăng/giảm 1")
        val.setStyleSheet(combo_style())
        head.addWidget(val)
        box.addLayout(head)
        slider = _StepSlider(Qt.Orientation.Horizontal)
        slider.setRange(-100, 100)
        slider.setValue(0)
        slider.setEnabled(False)
        slider.setToolTip(tip + " · lăn chuột: ±1 · double-click: về 0")
        slider.setStyleSheet(_SLIDER_QSS)
        # slider ↔ ô số đồng bộ 2 chiều; chỉ slider ghi vào Slot
        slider.valueChanged.connect(val.setValue)
        val.valueChanged.connect(slider.setValue)
        slider.valueChanged.connect(lambda v, a=attr: self._on_adjust(a, v))
        box.addWidget(slider)
        self._adjusters[attr] = (slider, val)
        return box

    def _show_adjust(self, attr: str, value: float):
        slider, val = self._adjusters[attr]
        v = int(round(value))
        for w in (slider, val):
            w.blockSignals(True)
            w.setValue(v)
            w.blockSignals(False)

    def _on_adjust(self, attr: str, v: int):
        idx = self.canvas.selected
        item = self.canvas.item
        if idx < 0 or item is None or item.slots[idx].path is None:
            return
        setattr(item.slots[idx], attr, float(v))
        self.canvas._render()

    def _apply_adjust_all(self):
        idx = self.canvas.selected
        item = self.canvas.item
        if idx < 0 or item is None or item.slots[idx].path is None:
            return
        src = item.slots[idx]
        for s in item.slots:
            if s.path:
                for attr in self._adjusters:
                    setattr(s, attr, getattr(src, attr))
        self.canvas._render()

    def _on_zoom(self, v: int):
        idx = self.canvas.selected
        item = self.canvas.item
        if idx < 0 or item is None or item.slots[idx].path is None:
            return
        item.slots[idx].zoom = 2 ** (v / 200.0 * math.log2(ZOOM_MAX))
        self.canvas.clamp_slot(idx)
        self.canvas._render()
        self.enhance_panel.refresh()      # hệ số phóng khi in phụ thuộc zoom
        self.slotEdited.emit()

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
        self.enhance_panel.refresh()
        self.slotEdited.emit()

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
        self.slotEdited.emit()
        self._on_slot_selected(idx)

    def _replace_slot(self):
        idx = self.canvas.selected
        if idx < 0:
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Chọn ảnh cho ô này", last_photo_dir(), IMAGE_FILE_FILTER)
        if not path:
            return
        remember_photo_dir(path)
        self.place_photos([path], idx)

    # ── đưa ảnh vào ô: thả / dán / đổi ảnh / dải ảnh (một đường dùng chung) ────
    def place_photos(self, paths: list[str], start: int = -1, rejected: int = 0) -> list[str]:
        """Đặt ảnh vào tờ đang sửa: ô `start` (thay ảnh cũ, giữ màu) rồi các ô TRỐNG kế
        tiếp; start = -1 → chỉ điền các ô trống từ đầu tờ. Trả ảnh còn dư (hết ô trống).
        File không đọc được bị bỏ (cộng với `rejected` của nơi gọi) và báo 1 dòng."""
        item = self.canvas.item
        ok = [p for p in paths if is_readable_image(p)]
        skipped = rejected + len(paths) - len(ok)
        paths = ok
        if item is None or not paths:
            if item is not None and skipped:
                self.show_notice(skipped_text(skipped))
            return paths
        if start >= 0:
            used, left = assign_paths(item, paths, start, replace_start=True)
        else:
            used, left = assign_paths(item, paths, 0)
        for i in used:
            self.canvas.clear_busy(i)            # ảnh mới: bỏ lớp phủ làm nét của ảnh cũ
            self.canvas.reload_slot_image(i, render=False)
        if used:
            self.canvas.select_slot(used[0])     # vẽ lại + cập nhật bảng công cụ
            self.photosPlaced.emit([item.slots[i].path for i in used])
            self.photosChanged.emit()
        notes = [f"Còn {len(left)} ảnh chưa đặt — tờ đã hết ô trống."] if left else []
        if skipped:
            notes.append(skipped_text(skipped))
        if notes:
            self.show_notice(" ".join(notes))
        if left:
            self.leftoverPhotos.emit(left)
        return left

    def paste_photos(self):
        if self.canvas.item is None or self.canvas._region_mode:
            return
        paths, rejected = paths_from_clipboard()
        if not paths:
            self.show_notice("Clipboard không có ảnh để dán."
                             if not rejected else skipped_text(rejected))
            return
        self.place_photos(paths, self.canvas.selected, rejected)

    def _on_photos_dropped(self, target: int, paths: list, rejected: int = 0):
        self.place_photos(paths, target, rejected)

    def _on_slot_activated(self, idx: int):
        item = self.canvas.item
        if item is not None and item.slots[idx].path is None:
            if idx != self.canvas.selected:
                self.canvas.select_slot(idx)
            self._replace_slot()

    def _on_swap_requested(self, a: int, b: int):
        item = self.canvas.item
        if item is None:
            return
        item.swap_slots(a, b)
        self.canvas.swap_slot_images(a, b)
        self.canvas.select_slot(b)
        self.photosChanged.emit()

    def show_notice(self, text: str, ms: int = 7000):
        """Dòng thông báo ngắn dưới khung xem (tự ẩn)."""
        self._notice_token += 1
        token = self._notice_token
        self.notice.setText(text)
        QTimer.singleShot(ms, lambda: token == self._notice_token and self.notice.setText(""))
