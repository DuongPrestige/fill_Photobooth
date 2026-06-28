import os
import shutil

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox,
    QFileDialog, QMessageBox, QLineEdit, QSizePolicy, QToolButton,
)
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QPixmap, QPainter, QImage, QColor

import frame_utils as fu
import shapes as sh
import models as m
from constants import ACCENT, GREEN, FRAMES_DIR
from ui.helpers import (
    btn_style, line_edit_style, make_checkerboard, combo_style,
    info_button, show_shortcuts_dialog,
)
from ui.frame_gallery import FrameGallery
from ui.region_edit import RegionEditMixin, _SHAPE_ITEMS
from ui.viewport_zoom import ViewportZoomMixin


# ──────────────────────────────────────────────
# Interactive region editor canvas
# ──────────────────────────────────────────────
class RegionEditorCanvas(ViewportZoomMixin, RegionEditMixin, QLabel):
    """Edit fill regions on a frame: add / move / resize / delete shapes.

    Region-editing behavior lives in RegionEditMixin; this host owns a flat
    `self.shapes` list and persists explicitly (FrameManager has a Save button),
    so _on_region_mutated only signals + redraws.
    """
    shapesChanged = pyqtSignal()
    selectionChanged = pyqtSignal(int)

    def __init__(self):
        super().__init__()
        self._init_region_edit()
        self._init_viewport()
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(360, 560)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setStyleSheet("background:#1a1a1a; border:1px solid #444; color:#888;")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setText("Chọn một khung bên trái để chỉnh vùng")

        # preview background: "checker" (transparency grid) or a hex color
        self._bg = "checker"
        self.frame_path: str | None = None
        self._frame_img: QImage | None = None
        self.shapes: list = []
        self._sel = -1

        # display mapping (set in _render)
        self._scale = 1.0
        self._ox = 0.0
        self._oy = 0.0

    # ── load / clear ─────────────────────────────────────────────────────────
    def load_frame(self, path: str):
        self.frame_path = path
        self._frame_img = m.cached_frame(path)
        self.shapes = m.resolve_regions(path)
        self._sel = -1
        self._reset_interaction()
        self.setText("")
        self._render()
        self.shapesChanged.emit()
        self.selectionChanged.emit(-1)

    def load_auto(self):
        """Repopulate the working copy from auto-detection (ignores saved manual)."""
        if not self.frame_path:
            return
        self.shapes = [sh.shape_from_any(w) for w in fu.detect_windows(self.frame_path)]
        self._sel = -1
        self._reset_interaction()
        self._render()
        self.shapesChanged.emit()
        self.selectionChanged.emit(-1)

    def clear(self):
        self.frame_path = None
        self._frame_img = None
        self.shapes = []
        self._sel = -1
        self._reset_interaction()
        self.setText("Chọn một khung bên trái để chỉnh vùng")
        self.setPixmap(QPixmap())

    @property
    def selected(self) -> int:
        return self._sel

    def set_bg(self, value: str):
        """Preview background behind the frame: 'checker' or a hex color."""
        self._bg = value
        self._render()

    # ── region-edit hooks ─────────────────────────────────────────────────────
    def _regions(self):
        return self.shapes

    def _region_frame_size(self):
        return self._frame_img.width(), self._frame_img.height()

    def _region_selected(self):
        return self._sel

    def _set_region_selected(self, idx):
        if idx != self._sel:
            self._sel = idx
            self.selectionChanged.emit(idx)

    def _on_region_added(self, shape):
        self.shapes.append(shape)

    def _on_region_removed(self, idx):
        self.shapes.pop(idx)

    def _on_region_mutated(self):
        # FrameManager persists explicitly via its Save button — just refresh.
        self.shapesChanged.emit()
        self._render()

    # ── rendering ──────────────────────────────────────────────────────────────
    def _render(self):
        if self._frame_img is None:
            return
        fw, fh = self._frame_img.width(), self._frame_img.height()
        ww, wh = self.width(), self.height()
        fit_scale = min(ww / fw, wh / fh) * 0.97
        self._scale = fit_scale * self._view_zoom
        disp_w = max(1, int(fw * self._scale))
        disp_h = max(1, int(fh * self._scale))
        self._clamp_view_pan(disp_w, disp_h, ww, wh)
        self._ox = (ww - disp_w) / 2 + self._view_pan_x
        self._oy = (wh - disp_h) / 2 + self._view_pan_y

        # strip background: checkerboard (show transparency) or a solid preview color
        if self._bg == "checker":
            strip_pix = make_checkerboard(disp_w, disp_h)
            margin = "#1a1a1a"
        else:
            strip_pix = QPixmap(disp_w, disp_h)
            strip_pix.fill(QColor(self._bg))
            margin = self._bg
        p_strip = QPainter(strip_pix)
        p_strip.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        frame_pix = QPixmap.fromImage(self._frame_img).scaled(
            disp_w, disp_h,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        p_strip.drawPixmap(0, 0, frame_pix)
        p_strip.end()

        pix = QPixmap(ww, wh)
        pix.fill(QColor(margin))
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.drawPixmap(int(self._ox), int(self._oy), strip_pix)
        p.save()
        p.translate(self._ox, self._oy)
        self._paint_regions(p, self._scale)
        p.restore()
        p.end()
        self.setPixmap(pix)

    # ── events (viewport nav handled by ViewportZoomMixin, else region edit) ──────
    def mousePressEvent(self, event):
        if self._view_mouse_press(event):
            return
        self._region_mouse_press(event)

    def mouseMoveEvent(self, event):
        if self._view_mouse_move(event):
            return
        self._region_mouse_move(event)

    def mouseReleaseEvent(self, event):
        if self._view_mouse_release(event):
            return
        self._region_mouse_release(event)

    def mouseDoubleClickEvent(self, event):
        self._region_double_click(event)

    def wheelEvent(self, event):
        self._view_wheel(event)

    def keyPressEvent(self, event):
        if self._view_key_press(event):
            return
        if not self._region_key(event):
            super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if self._view_key_release(event):
            return
        super().keyReleaseEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._render()


# ──────────────────────────────────────────────
# Frame manager mode (CRUD + region editing)
# ──────────────────────────────────────────────


class FrameManager(QWidget):
    """Manage frames: import PNG, rename, delete, and edit fill regions."""
    framesChanged = pyqtSignal()    # emitted when frames are added/removed
    layoutChanged = pyqtSignal()    # emitted when a layout tag changes (no reload needed)

    def __init__(self):
        super().__init__()
        self._current: str | None = None

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        # ── left: gallery + CRUD ──────────────────────────────────────────────
        left = QWidget()
        left.setFixedWidth(400)
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(6)

        title = QLabel("Khung ảnh")
        title.setStyleSheet("color:#ccc; font-weight:bold;")
        lv.addWidget(title)

        crud = QHBoxLayout()
        b_import = QPushButton("➕ Nhập PNG")
        b_import.clicked.connect(self._import_frames)
        b_import.setStyleSheet(btn_style(ACCENT))
        self.b_delete = QPushButton("🗑 Xoá khung")
        self.b_delete.setEnabled(False)
        self.b_delete.clicked.connect(self._delete_frame)
        self.b_delete.setStyleSheet(btn_style("#a33"))
        crud.addWidget(b_import)
        crud.addWidget(self.b_delete)
        lv.addLayout(crud)

        self.gallery = FrameGallery(multi=False)
        self.gallery.selectionChanged.connect(self._on_select)
        lv.addWidget(self.gallery, stretch=1)

        rename = QHBoxLayout()
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("Tên hiển thị của khung")
        self.name_edit.setStyleSheet(line_edit_style())
        self.name_edit.setEnabled(False)
        self.b_rename = QPushButton("Lưu tên")
        self.b_rename.setEnabled(False)
        self.b_rename.clicked.connect(self._save_name)
        self.b_rename.setStyleSheet(btn_style("#555"))
        rename.addWidget(self.name_edit, stretch=1)
        rename.addWidget(self.b_rename)
        lv.addLayout(rename)

        layout_row = QHBoxLayout()
        layout_lbl = QLabel("Loại khung:")
        layout_lbl.setStyleSheet("color:#aaa; font-size:11px;")
        layout_row.addWidget(layout_lbl)
        self.layout_combo = QComboBox()
        self.layout_combo.addItem("— Chưa phân loại —", None)
        for tag in m.LAYOUTS:
            self.layout_combo.addItem(tag, tag)
        self.layout_combo.setEnabled(False)
        self.layout_combo.currentIndexChanged.connect(self._save_layout)
        self.layout_combo.setStyleSheet(
            combo_style(bg="#2a2a2a", fg="#ccc", border="#444",
                        padding="3px 6px", font_size="11px")
        )
        layout_row.addWidget(self.layout_combo, stretch=1)
        self.b_guess_layout = QPushButton("🔍 Tự đoán")
        self.b_guess_layout.setEnabled(False)
        self.b_guess_layout.setFixedHeight(26)
        self.b_guess_layout.setCursor(Qt.CursorShape.PointingHandCursor)
        self.b_guess_layout.clicked.connect(self._auto_guess_layout)
        self.b_guess_layout.setStyleSheet(btn_style("#555"))
        layout_row.addWidget(self.b_guess_layout)
        lv.addLayout(layout_row)

        root.addWidget(left)

        # ── right: region editor ──────────────────────────────────────────────
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(8)

        bar = QHBoxLayout()
        bar.addWidget(QLabel("Hình:"))
        self.shape_combo = QComboBox()
        for label, _ in _SHAPE_ITEMS:
            self.shape_combo.addItem(label)
        self.shape_combo.setFixedWidth(110)
        self.shape_combo.setStyleSheet(combo_style())
        bar.addWidget(self.shape_combo)

        self.b_add = QPushButton("➕ Thêm vùng")
        self.b_add.setEnabled(False)
        self.b_add.clicked.connect(self._add_region)
        self.b_add.setStyleSheet(btn_style(ACCENT))
        bar.addWidget(self.b_add)

        self.b_del_region = QPushButton("🗑 Xoá vùng")
        self.b_del_region.setEnabled(False)
        self.b_del_region.clicked.connect(lambda: self.canvas.delete_selected())
        self.b_del_region.setStyleSheet(btn_style("#555"))
        bar.addWidget(self.b_del_region)

        self.b_auto = QPushButton("↺ Tự động lại")
        self.b_auto.setEnabled(False)
        self.b_auto.clicked.connect(self._redetect)
        self.b_auto.setStyleSheet(btn_style("#555"))
        bar.addWidget(self.b_auto)

        bar.addStretch()
        self.b_save = QPushButton("💾 Lưu vùng")
        self.b_save.setEnabled(False)
        self.b_save.clicked.connect(self._save_regions)
        self.b_save.setStyleSheet(btn_style(GREEN))
        bar.addWidget(self.b_save)
        rv.addLayout(bar)

        self.canvas = RegionEditorCanvas()
        self.canvas.shapesChanged.connect(self._on_shapes_changed)
        self.canvas.selectionChanged.connect(self._on_region_selected)
        rv.addWidget(self.canvas, stretch=1)

        bottom_row = QHBoxLayout()
        self.status = QLabel("")
        self.status.setStyleSheet("color:#aaa; font-size:11px;")
        bottom_row.addWidget(self.status, stretch=1)

        # background preview swatches (checkerboard + solid colors)
        bg_lbl = QLabel("Nền:")
        bg_lbl.setStyleSheet("color:#aaa; font-size:11px;")
        bottom_row.addWidget(bg_lbl)
        self._bg_swatches = []
        for value, tip in [("checker", "Ô caro (trong suốt)"), ("#000000", "Đen"),
                           ("#808080", "Xám"), ("#ffffff", "Trắng")]:
            b = QToolButton()
            b.setFixedSize(24, 24)
            b.setToolTip(f"Nền {tip}")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            if value == "checker":
                b.setText("▦")
            b.clicked.connect(lambda _, v=value: self._set_bg(v))
            self._bg_swatches.append((b, value))
            bottom_row.addWidget(b)

        bottom_row.addWidget(info_button(self._show_shortcuts))
        rv.addLayout(bottom_row)
        self._set_bg("checker")

        root.addWidget(right, stretch=1)

    # ── selection ──────────────────────────────────────────────────────────────
    def _on_select(self):
        if not self.gallery.selected:
            return
        path = self.gallery.selected[0]
        self._current = path
        self.canvas.load_frame(path)
        self.name_edit.setText(m.frame_display_name(path))
        self.name_edit.setEnabled(True)
        self.b_rename.setEnabled(True)
        self.b_delete.setEnabled(True)
        self.b_add.setEnabled(True)
        self.b_auto.setEnabled(True)
        self.b_save.setEnabled(True)
        self.b_guess_layout.setEnabled(True)
        # update layout combo without triggering _save_layout
        self.layout_combo.blockSignals(True)
        tag = m.get_layout(path)
        idx = m.LAYOUTS.index(tag) + 1 if tag in m.LAYOUTS else 0
        self.layout_combo.setCurrentIndex(idx)
        self.layout_combo.blockSignals(False)
        self.layout_combo.setEnabled(True)

    def _on_shapes_changed(self):
        n = len(self.canvas.shapes)
        warn = "" if n >= 2 else "  ⚠ cần ≥2 vùng để dùng làm khung photobooth"
        self.status.setText(f"{n} vùng" + warn)

    def _on_region_selected(self, idx: int):
        self.b_del_region.setEnabled(idx >= 0)

    # ── CRUD ─────────────────────────────────────────────────────────────────────
    def _import_frames(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Chọn khung PNG để nhập", m.last_photo_dir(),
            "Khung PNG (*.png)"
        )
        if not paths:
            return
        m.remember_photo_dir(paths[0])
        os.makedirs(FRAMES_DIR, exist_ok=True)
        added, failed = 0, []
        for src in paths:
            img = fu.load_image(src)
            if img is None:
                failed.append(os.path.basename(src))
                continue
            dst = self._unique_dest(os.path.basename(src))
            try:
                shutil.copy2(src, dst)
                added += 1
            except Exception:
                failed.append(os.path.basename(src))
        self.gallery.reload()
        self.framesChanged.emit()
        msg = f"Đã nhập {added} khung."
        if failed:
            msg += f"\nLỗi: {', '.join(failed)}"
        QMessageBox.information(self, "Nhập khung", msg)

    def _unique_dest(self, basename: str) -> str:
        name, ext = os.path.splitext(basename)
        dst = os.path.join(FRAMES_DIR, basename)
        i = 1
        while os.path.exists(dst):
            dst = os.path.join(FRAMES_DIR, f"{name}_{i}{ext}")
            i += 1
        return dst

    def _delete_frame(self):
        if not self._current:
            return
        name = m.frame_display_name(self._current)
        if QMessageBox.question(
            self, "Xoá khung",
            f"Xoá khung '{name}'?\nFile sẽ bị xoá khỏi thư mục frames/.",
        ) != QMessageBox.StandardButton.Yes:
            return
        path = self._current
        try:
            m.delete_frame(path)
        except OSError as e:
            QMessageBox.critical(self, "Lỗi", f"Không xoá được file:\n{e}")
            return
        self._current = None
        self.canvas.clear()
        self.name_edit.clear()
        for w in (self.name_edit, self.b_rename, self.b_delete,
                  self.b_add, self.b_auto, self.b_save, self.b_del_region,
                  self.layout_combo, self.b_guess_layout):
            w.setEnabled(False)
        self.status.setText("")
        self.gallery.reload()
        self.framesChanged.emit()

    def _save_name(self):
        if not self._current:
            return
        name = self.name_edit.text().strip()
        m.set_display_name(self._current, name)
        if self._current in self.gallery._thumbs:
            self.gallery._thumbs[self._current].setToolTip(
                name or os.path.basename(self._current))
        QMessageBox.information(self, "Đã lưu", "Đã lưu tên khung.")

    def _save_layout(self):
        if not self._current:
            return
        tag = self.layout_combo.currentData()
        m.set_layout(self._current, tag)
        self.gallery.refresh_layout_tags()
        self.layoutChanged.emit()   # lightweight: other galleries re-apply filter only

    def _auto_guess_layout(self):
        if not self._current or not self.canvas.shapes:
            return
        tag = m.guess_layout(self.canvas.shapes)
        if tag is None:
            self.status.setText(
                f"{len(self.canvas.shapes)} vùng — không đoán được loại khung")
            return
        # set combo (triggers _save_layout via signal)
        idx = m.LAYOUTS.index(tag) + 1 if tag in m.LAYOUTS else 0
        self.layout_combo.setCurrentIndex(idx)
        self.status.setText(
            f"{len(self.canvas.shapes)} vùng → tự đoán: {tag}")

    # ── shortcuts dialog ─────────────────────────────────────────────────────────
    def _show_shortcuts(self):
        show_shortcuts_dialog(self, [
            ("🔍  Điều hướng khung nhìn", [
                ("Ctrl + Lăn chuột", "Zoom in / out canvas (tâm = con trỏ)"),
                ("Giữ Space + Kéo", "Di chuyển khung nhìn (pan)"),
                ("Giữ chuột giữa + Kéo", "Di chuyển khung nhìn (pan)"),
                ("Ctrl + Space", "Fit về vừa màn hình"),
            ]),
            ("🎨  Chỉnh sửa vùng fill", [
                ("Thêm vùng → Kéo để vẽ", "Tạo vùng mới (rect / elip / sao)"),
                ("Thêm vùng → Bấm từng điểm", "Thêm điểm đa giác"),
                ("Double-click", "Đóng đa giác"),
                ("Bấm vào vùng", "Chọn vùng"),
                ("Kéo vùng", "Di chuyển vùng"),
                ("Kéo ô vuông nhỏ", "Resize vùng"),
                ("Delete", "Xóa vùng đang chọn"),
                ("Escape", "Hủy đang vẽ"),
            ]),
        ])

    def _set_bg(self, value: str):
        self.canvas.set_bg(value)
        for b, v in self._bg_swatches:
            active = (v == value)
            border = "#0078d4" if active else "#555"
            width = 3 if active else 1
            if v == "checker":
                b.setStyleSheet(
                    f"QToolButton {{ background:#2a2a2a; color:#aaa;"
                    f"border:{width}px solid {border}; border-radius:4px; font-size:13px; }}"
                    "QToolButton:hover { border-color:#88ccff; }"
                )
            else:
                b.setStyleSheet(
                    f"QToolButton {{ background:{v}; border:{width}px solid {border};"
                    f"border-radius:4px; }}"
                    "QToolButton:hover { border-color:#88ccff; }"
                )

    # ── region editing ──────────────────────────────────────────────────────────
    def _add_region(self):
        shape_type = _SHAPE_ITEMS[self.shape_combo.currentIndex()][1]
        self.canvas.start_add(shape_type)

    def _redetect(self):
        self.canvas.load_auto()

    def _save_regions(self):
        if not self._current:
            return
        shapes = self.canvas.shapes
        if len(shapes) < 2:
            if QMessageBox.question(
                self, "Ít hơn 2 vùng",
                f"Khung này chỉ có {len(shapes)} vùng. Khung photobooth cần ≥2 ô "
                "để dùng trong chế độ ghép.\nVẫn lưu?",
            ) != QMessageBox.StandardButton.Yes:
                return
        m.set_manual_regions(self._current, shapes)
        QMessageBox.information(
            self, "Đã lưu",
            f"Đã lưu {len(shapes)} vùng cho khung này.\n"
            "Vùng đã lưu sẽ được dùng thay cho tự động dò.")
