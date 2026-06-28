import os
import shutil

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox,
    QFileDialog, QMessageBox, QLineEdit, QSizePolicy,
)
from PyQt6.QtCore import Qt, QRectF, QPointF, pyqtSignal
from PyQt6.QtGui import QPixmap, QPainter, QColor, QPen, QTransform, QImage

import frame_utils as fu
import shapes as sh
import models as m
from constants import ACCENT, GREEN, FRAMES_DIR
from ui.helpers import btn_style, line_edit_style, make_checkerboard
from ui.frame_gallery import FrameGallery


# region outline colors
_SEL = QColor(ACCENT)
_IDLE = QColor(0, 200, 255, 180)
_HANDLE = 7          # handle square half-size (display px)
_MIN_AREA = 100      # discard regions smaller than this (frame px²)


# ──────────────────────────────────────────────
# Interactive region editor canvas
# ──────────────────────────────────────────────
class RegionEditorCanvas(QLabel):
    """Edit fill regions on a frame: add / move / resize / delete shapes.

    Mirrors StripCanvas's display mapping, but edits geometry instead of photo
    transforms and composites nothing — it only draws the frame (over a
    checkerboard so transparency shows) plus shape outlines and handles.
    """
    shapesChanged = pyqtSignal()
    selectionChanged = pyqtSignal(int)

    def __init__(self):
        super().__init__()
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(360, 560)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setStyleSheet("background:#1a1a1a; border:1px solid #444; color:#888;")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setText("Chọn một khung bên trái để chỉnh vùng")

        self.frame_path: str | None = None
        self._frame_img: QImage | None = None
        self.shapes: list = []
        self._sel = -1

        # display mapping
        self._scale = 1.0
        self._ox = 0.0
        self._oy = 0.0

        # interaction
        self._mode = "idle"       # idle | creating | creating_poly | moving | resizing
        self._pending_type: str | None = None
        self._active_handle = -1
        self._drag_start = (0.0, 0.0)
        self._orig_shape_dict = None
        self._poly_pts: list = []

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

    def _reset_interaction(self):
        self._mode = "idle"
        self._pending_type = None
        self._active_handle = -1
        self._poly_pts = []
        self._orig_shape_dict = None

    # ── public actions ────────────────────────────────────────────────────────
    def start_add(self, shape_type: str):
        self._pending_type = shape_type
        self._sel = -1
        if shape_type == "polygon":
            self._mode = "creating_poly"
            self._poly_pts = []
        else:
            self._mode = "creating"
        self.selectionChanged.emit(-1)
        self._render()

    def delete_selected(self):
        if 0 <= self._sel < len(self.shapes):
            del self.shapes[self._sel]
            self._sel = -1
            self._render()
            self.shapesChanged.emit()
            self.selectionChanged.emit(-1)

    @property
    def selected(self) -> int:
        return self._sel

    # ── rendering ──────────────────────────────────────────────────────────────
    def _render(self):
        if self._frame_img is None:
            return
        fw, fh = self._frame_img.width(), self._frame_img.height()
        ww, wh = self.width(), self.height()
        self._scale = min(ww / fw, wh / fh) * 0.97
        disp_w = max(1, int(fw * self._scale))
        disp_h = max(1, int(fh * self._scale))
        self._ox = (ww - disp_w) / 2
        self._oy = (wh - disp_h) / 2

        pix = make_checkerboard(disp_w, disp_h)
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        frame_pix = QPixmap.fromImage(self._frame_img).scaled(
            disp_w, disp_h,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        p.drawPixmap(0, 0, frame_pix)

        xform = QTransform().scale(self._scale, self._scale)
        for i, s in enumerate(self.shapes):
            sel = (i == self._sel)
            pen = QPen(_SEL if sel else _IDLE, 3 if sel else 2)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(xform.map(s.clip_path()))
            # number label at bbox center
            x0, y0, x1, y1 = s.bounds()
            r = QRectF(x0 * self._scale, y0 * self._scale,
                       (x1 - x0) * self._scale, (y1 - y0) * self._scale)
            p.setPen(QColor(255, 255, 255, 220))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, str(i + 1))

        # handles on selected shape
        if 0 <= self._sel < len(self.shapes):
            p.setPen(QPen(QColor("white"), 1))
            p.setBrush(_SEL)
            for hx, hy in self.shapes[self._sel].handles():
                cx, cy = hx * self._scale, hy * self._scale
                p.drawRect(QRectF(cx - _HANDLE, cy - _HANDLE,
                                  2 * _HANDLE, 2 * _HANDLE))

        # in-progress polygon
        if self._mode == "creating_poly" and self._poly_pts:
            p.setPen(QPen(_SEL, 2, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            for j in range(len(self._poly_pts) - 1):
                x0, y0 = self._poly_pts[j]
                x1, y1 = self._poly_pts[j + 1]
                p.drawLine(QPointF(x0 * self._scale, y0 * self._scale),
                           QPointF(x1 * self._scale, y1 * self._scale))
            p.setBrush(_SEL)
            for x, y in self._poly_pts:
                p.drawEllipse(QPointF(x * self._scale, y * self._scale), 4, 4)

        p.end()
        self.setPixmap(pix)

    # ── coordinate helpers ──────────────────────────────────────────────────────
    def _widget_to_frame(self, pos):
        return ((pos.x() - self._ox) / self._scale,
                (pos.y() - self._oy) / self._scale)

    def _clamp_pt(self, x, y):
        if self._frame_img is None:
            return x, y
        w, h = self._frame_img.width(), self._frame_img.height()
        return max(0.0, min(w, x)), max(0.0, min(h, y))

    def _handle_at(self, fx, fy) -> int:
        """Index of the handle of the selected shape near (fx,fy), or -1."""
        if not (0 <= self._sel < len(self.shapes)):
            return -1
        tol = (_HANDLE + 3) / self._scale
        for i, (hx, hy) in enumerate(self.shapes[self._sel].handles()):
            if abs(fx - hx) <= tol and abs(fy - hy) <= tol:
                return i
        return -1

    def _shape_at(self, fx, fy) -> int:
        for i in reversed(range(len(self.shapes))):
            if self.shapes[i].contains(fx, fy):
                return i
        return -1

    # ── events ──────────────────────────────────────────────────────────────────
    def mousePressEvent(self, event):
        if self._frame_img is None:
            return
        fx, fy = self._widget_to_frame(event.pos())
        fx, fy = self._clamp_pt(fx, fy)

        if self._mode == "creating_poly":
            # close if clicking near the first point with ≥3 points
            if (len(self._poly_pts) >= 3
                    and abs(fx - self._poly_pts[0][0]) <= (_HANDLE + 3) / self._scale
                    and abs(fy - self._poly_pts[0][1]) <= (_HANDLE + 3) / self._scale):
                self._finish_polygon()
                return
            self._poly_pts.append((fx, fy))
            self._render()
            return

        if self._mode == "creating" and self._pending_type:
            self._drag_start = (fx, fy)
            cls = self._cls_for(self._pending_type)
            self.shapes.append(cls.from_bbox(fx, fy, fx + 1, fy + 1))
            self._sel = len(self.shapes) - 1
            return

        # select / move / resize
        h = self._handle_at(fx, fy)
        if h >= 0:
            self._mode = "resizing"
            self._active_handle = h
            return
        idx = self._shape_at(fx, fy)
        if idx != self._sel:
            self._sel = idx
            self.selectionChanged.emit(idx)
        if idx >= 0:
            self._mode = "moving"
            self._drag_start = (fx, fy)
        self._render()

    def mouseMoveEvent(self, event):
        if self._frame_img is None:
            return
        fx, fy = self._widget_to_frame(event.pos())
        fx, fy = self._clamp_pt(fx, fy)

        if self._mode == "creating" and self._sel >= 0:
            x0, y0 = self._drag_start
            cls = self._cls_for(self._pending_type)
            self.shapes[self._sel] = cls.from_bbox(x0, y0, fx, fy)
            self._render()
        elif self._mode == "moving" and self._sel >= 0:
            ox, oy = self._drag_start
            self.shapes[self._sel].translate(fx - ox, fy - oy)
            self._drag_start = (fx, fy)
            self._render()
        elif self._mode == "resizing" and self._sel >= 0:
            self.shapes[self._sel].move_handle(self._active_handle, fx, fy)
            self._render()

    def mouseReleaseEvent(self, event):
        if self._mode == "creating" and self._sel >= 0:
            # discard too-small regions
            if self.shapes[self._sel].area() < _MIN_AREA:
                del self.shapes[self._sel]
                self._sel = -1
            self._mode = "idle"
            self._pending_type = None
            self.shapesChanged.emit()
            self.selectionChanged.emit(self._sel)
            self._render()
        elif self._mode in ("moving", "resizing"):
            self._mode = "idle"
            self._active_handle = -1
            self.shapesChanged.emit()
            self._render()

    def mouseDoubleClickEvent(self, event):
        if self._mode == "creating_poly":
            self._finish_polygon()

    def keyPressEvent(self, event):
        k = event.key()
        if k in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.delete_selected()
        elif k == Qt.Key.Key_Return or k == Qt.Key.Key_Enter:
            if self._mode == "creating_poly":
                self._finish_polygon()
        elif k == Qt.Key.Key_Escape:
            if self._mode == "creating_poly":
                self._poly_pts = []
                self._mode = "idle"
                self._pending_type = None
                self._render()
        else:
            super().keyPressEvent(event)

    def _finish_polygon(self):
        if len(self._poly_pts) >= 3:
            poly = sh.PolygonShape(self._poly_pts)
            if poly.area() >= _MIN_AREA:
                self.shapes.append(poly)
                self._sel = len(self.shapes) - 1
        self._poly_pts = []
        self._mode = "idle"
        self._pending_type = None
        self.shapesChanged.emit()
        self.selectionChanged.emit(self._sel)
        self._render()

    @staticmethod
    def _cls_for(shape_type: str):
        return {
            "rect": sh.RectShape,
            "ellipse": sh.EllipseShape,
            "star": sh.StarShape,
            "polygon": sh.PolygonShape,
        }[shape_type]

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._render()


# ──────────────────────────────────────────────
# Mode C — frame management (CRUD + region editing)
# ──────────────────────────────────────────────
_SHAPE_ITEMS = [
    ("Chữ nhật", "rect"),
    ("Elip / Tròn", "ellipse"),
    ("Ngôi sao", "star"),
    ("Đa giác", "polygon"),
]


class FrameManager(QWidget):
    """Manage frames: import PNG, rename, delete, and edit fill regions."""
    framesChanged = pyqtSignal()   # emitted when frames are added/removed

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
        self.shape_combo.setStyleSheet(
            "QComboBox { background:#3a3a3a; color:white; border:1px solid #555;"
            "padding:4px 8px; border-radius:4px; }"
            "QComboBox QAbstractItemView { background:#3a3a3a; color:white; }"
        )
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

        hint = QLabel(
            "Bấm 'Thêm vùng' rồi kéo trên khung để tạo (đa giác: bấm từng điểm, "
            "double-click để đóng) · Bấm vào vùng để chọn · Kéo để di chuyển · "
            "Kéo ô vuông để chỉnh kích thước · Delete để xoá vùng đang chọn."
        )
        hint.setStyleSheet("color:#777; font-size:11px;")
        hint.setWordWrap(True)
        rv.addWidget(hint)

        self.status = QLabel("")
        self.status.setStyleSheet("color:#aaa; font-size:11px;")
        rv.addWidget(self.status)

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
            os.remove(path)
        except OSError as e:
            QMessageBox.critical(self, "Lỗi", f"Không xoá được file:\n{e}")
            return
        m.delete_frame_meta(path)
        fu.forget_cache(path)
        self._current = None
        self.canvas.clear()
        self.name_edit.clear()
        for w in (self.name_edit, self.b_rename, self.b_delete,
                  self.b_add, self.b_auto, self.b_save, self.b_del_region):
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
