import sys
import os
import math

from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QScrollArea, QGridLayout, QLabel, QPushButton, QFileDialog,
    QSlider, QSizePolicy, QToolButton, QMessageBox, QComboBox,
    QStackedWidget, QLineEdit, QListWidget, QListWidgetItem, QFrame,
    QProgressDialog, QAbstractItemView, QListView, QStyledItemDelegate,
)
from PyQt6.QtCore import Qt, QRectF, QPointF, QSizeF, pyqtSignal, QSize, QRect
from PyQt6.QtGui import (
    QPixmap, QPainter, QImage, QColor, QIcon, QPen,
)

import frame_utils as fu


# When frozen by PyInstaller, resolve paths next to the .exe (not the temp
# extraction dir) so frames/ and output/ live beside the application.
if getattr(sys, "frozen", False):
    BASE = os.path.dirname(sys.executable)
else:
    BASE = os.path.dirname(os.path.abspath(__file__))
FRAMES_DIR = os.path.join(BASE, "frames")
OUTPUT_DIR = os.path.join(BASE, "output")

SLOTS_PER_PTB = 4
ACCENT = "#0078d4"
GREEN = "#107c41"

# zoom multiplier relative to the cover scale. 1.0 = exactly fills the window
# (the minimum — never smaller, so no empty space can appear inside a slot).
ZOOM_MIN = 1.0
ZOOM_MAX = 4.0

# photobooth strip aspect (height / width) ≈ 2650/880
STRIP_ASPECT = 3.011
OV_COLS = 5                # PTBs per row in the overview
OV_MASTER_W = 320          # master thumbnail width (scaled down per tile, crisp)

# small cache of frame QImages (frames are reused a lot when cycling)
_frame_cache: dict[str, QImage] = {}

# remember the folder the user last picked photos from
_last_photo_dir = os.path.expanduser("~")


def last_photo_dir() -> str:
    return _last_photo_dir if os.path.isdir(_last_photo_dir) else os.path.expanduser("~")


def remember_photo_dir(path: str):
    global _last_photo_dir
    d = path if os.path.isdir(path) else os.path.dirname(path)
    if d and os.path.isdir(d):
        _last_photo_dir = d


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


def cached_frame(path: str) -> QImage | None:
    img = _frame_cache.get(path)
    if img is None:
        img = fu.load_image(path)
        if img is not None:
            _frame_cache[path] = img
    return img


# ──────────────────────────────────────────────
# Data model
# ──────────────────────────────────────────────
class Slot:
    __slots__ = ("path", "zoom", "dx", "dy")

    def __init__(self):
        self.path: str | None = None
        self.zoom: float = 1.0
        self.dx: float = 0.0
        self.dy: float = 0.0

    def reset_transform(self):
        self.zoom = 1.0
        self.dx = 0.0
        self.dy = 0.0


class PtbItem:
    def __init__(self, frame_path: str, windows: list, n_slots: int):
        self.frame_path = frame_path
        self.windows = windows
        self.slots = [Slot() for _ in range(n_slots)]

    def filled(self) -> int:
        return sum(1 for s in self.slots if s.path)

    def is_partial(self) -> bool:
        return self.filled() < len(self.slots)


def render_item(item: PtbItem, fmt: str = "PNG") -> QImage | None:
    """Load frame + photos fresh, compose, return full-res QImage. Streaming-friendly."""
    frame = cached_frame(item.frame_path)
    if frame is None:
        return None
    slot_dicts = []
    for s in item.slots:
        if s.path:
            img = fu.load_image(s.path)
            slot_dicts.append(
                {"image": img, "zoom": s.zoom, "dx": s.dx, "dy": s.dy} if img else None
            )
        else:
            slot_dicts.append(None)
    return fu.compose_strip(frame, item.windows, slot_dicts, fmt)


# ──────────────────────────────────────────────
# Shared styling helpers
# ──────────────────────────────────────────────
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


# ──────────────────────────────────────────────
# Frame gallery thumbnail
# ──────────────────────────────────────────────
class FrameThumb(QToolButton):
    activated = pyqtSignal(str)

    THUMB_W = 82
    THUMB_H = 247

    def __init__(self, path: str):
        super().__init__()
        self.path = path
        self._checked_visual = False
        self.setFixedSize(self.THUMB_W + 10, self.THUMB_H + 10)
        self.setToolTip(os.path.basename(path))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._build_icon()
        self._apply_style()
        self.clicked.connect(lambda: self.activated.emit(self.path))

    def _build_icon(self):
        pix = QPixmap(self.path)
        bg = QPixmap(self.THUMB_W, self.THUMB_H)
        bg.fill(QColor("#000000"))
        if not pix.isNull():
            p = QPainter(bg)
            scaled = pix.scaled(
                self.THUMB_W, self.THUMB_H,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            x = (self.THUMB_W - scaled.width()) // 2
            y = (self.THUMB_H - scaled.height()) // 2
            p.drawPixmap(x, y, scaled)
            p.end()
        self.setIcon(QIcon(bg))
        self.setIconSize(QSize(self.THUMB_W, self.THUMB_H))

    def set_selected(self, on: bool):
        self._checked_visual = on
        self._apply_style()

    def _apply_style(self):
        border = ACCENT if self._checked_visual else "#444"
        self.setStyleSheet(
            f"QToolButton {{ border:2px solid {border}; background:#000000;"
            f"border-radius:6px; padding:0px; }}"
            "QToolButton:hover { border-color:#88ccff; }"
        )


class FrameGallery(QWidget):
    """Scrollable grid of frame thumbnails. single or multi selection."""
    selectionChanged = pyqtSignal()

    def __init__(self, multi: bool = False):
        super().__init__()
        self.multi = multi
        self.selected: list[str] = []
        self._thumbs: dict[str, FrameThumb] = {}

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Tìm khung...")
        self.search.setStyleSheet(line_edit_style())
        self.search.textChanged.connect(self._filter)
        v.addWidget(self.search)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { border:none; background:#000000; }")
        holder = QWidget()
        holder.setStyleSheet("background:#000000;")
        self.grid = QGridLayout(holder)
        self.grid.setSpacing(6)
        self.grid.setContentsMargins(4, 4, 4, 4)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll.setWidget(holder)
        v.addWidget(scroll)

        self._load()

    def _load(self):
        if not os.path.isdir(FRAMES_DIR):
            self.grid.addWidget(QLabel("Thư mục frames/ không tồn tại"), 0, 0)
            return
        paths = sorted(
            os.path.join(FRAMES_DIR, f)
            for f in os.listdir(FRAMES_DIR)
            if f.lower().endswith(".png")
        )
        if not paths:
            lbl = QLabel("Chưa có khung trong frames/")
            lbl.setStyleSheet("color:#888;")
            self.grid.addWidget(lbl, 0, 0)
            return
        COLS = 4
        for i, p in enumerate(paths):
            t = FrameThumb(p)
            t.activated.connect(self._on_thumb)
            self._thumbs[p] = t
            self.grid.addWidget(t, i // COLS, i % COLS)

    def _on_thumb(self, path: str):
        if self.multi:
            if path in self.selected:
                self.selected.remove(path)
            else:
                self.selected.append(path)
            self._thumbs[path].set_selected(path in self.selected)
        else:
            for p, t in self._thumbs.items():
                t.set_selected(p == path)
            self.selected = [path]
        self.selectionChanged.emit()

    def _filter(self, text: str):
        text = text.lower()
        for p, t in self._thumbs.items():
            t.setVisible(text in os.path.basename(p).lower())

    def clear_selection(self):
        self.selected = []
        for t in self._thumbs.values():
            t.set_selected(False)


# ──────────────────────────────────────────────
# Interactive strip canvas (frame + slots)
# ──────────────────────────────────────────────
class StripCanvas(QLabel):
    slotSelected = pyqtSignal(int)   # index, or -1

    def __init__(self):
        super().__init__()
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(360, 560)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._bg = "#000000"
        self._apply_bg()
        self.setText("Chọn khung để bắt đầu")

        self.item: PtbItem | None = None
        self._frame_img: QImage | None = None
        self._slot_imgs: list[QImage | None] = []
        self._sel = -1

        # display mapping
        self._scale = 1.0
        self._ox = 0.0
        self._oy = 0.0

        self._drag = None
        self._drag_dx0 = 0.0
        self._drag_dy0 = 0.0

    def _apply_bg(self):
        # contrast text color so the placeholder stays readable on any bg
        txt = "#888" if self._bg != "#ffffff" else "#666"
        self.setStyleSheet(
            f"background:{self._bg}; border:1px solid #444; color:{txt};")

    def set_bg(self, color: str):
        self._bg = color
        self._apply_bg()

    # ── load ────────────────────────────────────
    def load_item(self, item: PtbItem):
        self.item = item
        self._frame_img = cached_frame(item.frame_path)
        self._slot_imgs = []
        for s in item.slots:
            self._slot_imgs.append(fu.load_image(s.path) if s.path else None)
        self._sel = -1
        self.setText("")
        self._render()

    def clear(self):
        self.item = None
        self._frame_img = None
        self._slot_imgs = []
        self._sel = -1
        self.setText("Chọn khung để bắt đầu")
        self.setPixmap(QPixmap())

    def reload_slot_image(self, idx: int):
        s = self.item.slots[idx]
        self._slot_imgs[idx] = fu.load_image(s.path) if s.path else None
        self._render()

    @property
    def selected(self) -> int:
        return self._sel

    def select_slot(self, idx: int):
        self._sel = idx
        self._render()
        self.slotSelected.emit(idx)

    # ── compose for preview ─────────────────────
    def _build_slot_dicts(self):
        out = []
        for s, img in zip(self.item.slots, self._slot_imgs):
            if img is not None:
                out.append({"image": img, "zoom": s.zoom, "dx": s.dx, "dy": s.dy})
            else:
                out.append(None)
        return out

    def _render(self):
        if self.item is None or self._frame_img is None:
            return
        fw, fh = self._frame_img.width(), self._frame_img.height()
        composed = fu.compose_strip(
            self._frame_img, self.item.windows, self._build_slot_dicts(), "PNG"
        )

        ww, wh = self.width(), self.height()
        self._scale = min(ww / fw, wh / fh) * 0.97
        disp_w = max(1, int(fw * self._scale))
        disp_h = max(1, int(fh * self._scale))
        self._ox = (ww - disp_w) / 2
        self._oy = (wh - disp_h) / 2

        pix = QPixmap.fromImage(composed).scaled(
            disp_w, disp_h,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )

        # draw slot outlines + selection highlight onto a copy
        p = QPainter(pix)
        for i, win in enumerate(self.item.windows):
            x0, y0, x1, y1 = win
            r = QRectF(x0 * self._scale, y0 * self._scale,
                       (x1 - x0) * self._scale, (y1 - y0) * self._scale)
            empty = self.item.slots[i].path is None
            if i == self._sel:
                pen = QPen(QColor(ACCENT), 3, Qt.PenStyle.SolidLine)
            elif empty:
                pen = QPen(QColor(255, 180, 0, 200), 2, Qt.PenStyle.DashLine)
            else:
                pen = QPen(QColor(255, 255, 255, 60), 1, Qt.PenStyle.SolidLine)
            p.setPen(pen)
            p.drawRect(r)
            if empty:
                p.setPen(QColor(255, 200, 60))
                p.drawText(r, Qt.AlignmentFlag.AlignCenter, f"Ô {i+1}\n(trống)")
        p.end()

        self.setPixmap(pix)

    # ── coordinate mapping ──────────────────────
    def _widget_to_frame(self, pos) -> tuple[float, float]:
        fx = (pos.x() - self._ox) / self._scale
        fy = (pos.y() - self._oy) / self._scale
        return fx, fy

    def _slot_at(self, fx: float, fy: float) -> int:
        for i, (x0, y0, x1, y1) in enumerate(self.item.windows):
            if x0 <= fx <= x1 and y0 <= fy <= y1:
                return i
        return -1

    # ── events ──────────────────────────────────
    def mousePressEvent(self, event):
        if self.item is None:
            return
        fx, fy = self._widget_to_frame(event.pos())
        idx = self._slot_at(fx, fy)
        if idx != self._sel:
            self._sel = idx
            self.slotSelected.emit(idx)
            self._render()
        if (event.button() == Qt.MouseButton.LeftButton and idx >= 0
                and self.item.slots[idx].path):
            self._drag = event.pos()
            self._drag_dx0 = self.item.slots[idx].dx
            self._drag_dy0 = self.item.slots[idx].dy
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def clamp_slot(self, idx: int):
        """Keep zoom >= cover and pan within bounds so the window is always
        fully covered (no empty space can appear inside the slot)."""
        s = self.item.slots[idx]
        img = self._slot_imgs[idx]
        if img is None:
            return
        x0, y0, x1, y1 = self.item.windows[idx]
        ww, wh = x1 - x0, y1 - y0
        pw, ph = img.width(), img.height()
        base = max(ww / pw, wh / ph)          # cover scale
        s.zoom = max(ZOOM_MIN, min(ZOOM_MAX, s.zoom))
        sw, sh = pw * base * s.zoom, ph * base * s.zoom
        half_x = max(0.0, (sw - ww) / 2.0)
        half_y = max(0.0, (sh - wh) / 2.0)
        s.dx = max(-half_x, min(half_x, s.dx))
        s.dy = max(-half_y, min(half_y, s.dy))

    def mouseMoveEvent(self, event):
        if self._drag is not None and self._sel >= 0:
            delta = event.pos() - self._drag
            s = self.item.slots[self._sel]
            s.dx = self._drag_dx0 + delta.x() / self._scale
            s.dy = self._drag_dy0 + delta.y() / self._scale
            self.clamp_slot(self._sel)
            self._render()

    def mouseReleaseEvent(self, event):
        self._drag = None
        self.setCursor(Qt.CursorShape.ArrowCursor)

    def wheelEvent(self, event):
        if (self._sel >= 0 and self.item and self.item.slots[self._sel].path
                and (event.modifiers() & Qt.KeyboardModifier.ControlModifier)):
            s = self.item.slots[self._sel]
            s.zoom *= 1.1 if event.angleDelta().y() > 0 else 0.9
            self.clamp_slot(self._sel)
            self._render()
            self.slotSelected.emit(self._sel)   # refresh slider
            event.accept()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._render()


# ──────────────────────────────────────────────
# Strip editor (canvas + per-slot controls) — reused by Mode A & B
# ──────────────────────────────────────────────
class StripEditor(QWidget):
    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)

        self.canvas = StripCanvas()
        self.canvas.slotSelected.connect(self._on_slot_selected)
        v.addWidget(self.canvas, stretch=1)

        # background picker + hint
        bg_row = QHBoxLayout()
        bg_lbl = QLabel("Nền xem trước:")
        bg_lbl.setStyleSheet("color:#aaa; font-size:11px;")
        bg_row.addWidget(bg_lbl)
        self._bg_swatches = []
        for color, tip in [("#000000", "Đen"), ("#808080", "Xám"),
                           ("#ffffff", "Trắng")]:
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

        # slot controls row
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
            # zoom mult -> slider: v=0 -> ZOOM_MIN (cover), v=200 -> ZOOM_MAX
            zoom = item.slots[idx].zoom
            v = 200 * math.log2(zoom) / math.log2(ZOOM_MAX)
            self.zoom.setValue(int(max(0, min(200, v))))
            self.zoom.blockSignals(False)

    def _on_zoom(self, v: int):
        idx = self.canvas.selected
        item = self.canvas.item
        if idx < 0 or item is None or item.slots[idx].path is None:
            return
        # slider 0..200 -> zoom ZOOM_MIN..ZOOM_MAX (exp); never below cover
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


# ──────────────────────────────────────────────
# Mode A — single strip
# ──────────────────────────────────────────────
class ModeA(QWidget):
    def __init__(self):
        super().__init__()
        self.item: PtbItem | None = None

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        # left gallery
        left = QWidget()
        left.setFixedWidth(400)
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        title = QLabel("Chọn khung")
        title.setStyleSheet("color:#ccc; font-weight:bold;")
        lv.addWidget(title)
        self.gallery = FrameGallery(multi=False)
        self.gallery.selectionChanged.connect(self._on_frame)
        lv.addWidget(self.gallery)
        root.addWidget(left)

        # right editor
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(8)

        top = QHBoxLayout()
        self.btn_load = QPushButton(f"Tải {SLOTS_PER_PTB} ảnh")
        self.btn_load.setFixedHeight(38)
        self.btn_load.setEnabled(False)
        self.btn_load.clicked.connect(self._load_photos)
        self.btn_load.setStyleSheet(btn_style(ACCENT))
        top.addWidget(self.btn_load)
        top.addStretch()

        top.addWidget(QLabel("Định dạng:"))
        self.fmt = QComboBox()
        self.fmt.addItems(["PNG", "JPG"])
        self.fmt.setFixedWidth(80)
        self.fmt.setStyleSheet(
            "QComboBox { background:#3a3a3a; color:white; border:1px solid #555;"
            "padding:4px 8px; border-radius:4px; }"
            "QComboBox QAbstractItemView { background:#3a3a3a; color:white; }"
        )
        top.addWidget(self.fmt)
        self.btn_export = QPushButton("💾 Xuất ảnh")
        self.btn_export.setFixedHeight(38)
        self.btn_export.setEnabled(False)
        self.btn_export.clicked.connect(self._export)
        self.btn_export.setStyleSheet(btn_style(GREEN))
        top.addWidget(self.btn_export)
        rv.addLayout(top)

        self.editor = StripEditor()
        rv.addWidget(self.editor, stretch=1)
        root.addWidget(right, stretch=1)

    def _on_frame(self):
        if not self.gallery.selected:
            return
        path = self.gallery.selected[0]
        windows = fu.detect_windows(path)
        if len(windows) < 2:
            QMessageBox.warning(
                self, "Khung không hợp lệ",
                "Khung này không có đủ ô trong suốt (cần ≥2 ô).\n"
                "Hãy chọn khung photobooth dạng strip."
            )
            return
        # preserve existing photos if same slot count
        old = self.item
        self.item = PtbItem(path, windows, len(windows))
        if old and len(old.slots) == len(self.item.slots):
            for ns, os_ in zip(self.item.slots, old.slots):
                ns.path = os_.path
                ns.zoom, ns.dx, ns.dy = os_.zoom, os_.dx, os_.dy
        self.editor.load_item(self.item)
        self.btn_load.setEnabled(True)
        self._update_export_enabled()

    def _load_photos(self):
        if self.item is None:
            return
        n = len(self.item.slots)
        paths, _ = QFileDialog.getOpenFileNames(
            self, f"Chọn ảnh (tối đa {n})",
            last_photo_dir(),
            "Ảnh (*.jpg *.jpeg *.png *.bmp *.webp *.tiff)"
        )
        if not paths:
            return
        remember_photo_dir(paths[0])
        for i, p in enumerate(paths[:n]):
            self.item.slots[i].path = p
            self.item.slots[i].reset_transform()
        self.editor.load_item(self.item)
        self._update_export_enabled()
        if len(paths) > n:
            QMessageBox.information(
                self, "Đã chọn nhiều ảnh",
                f"Bạn chọn {len(paths)} ảnh nhưng khung chỉ có {n} ô.\n"
                f"Đã dùng {n} ảnh đầu tiên.")

    def _update_export_enabled(self):
        self.btn_export.setEnabled(self.item is not None and self.item.filled() > 0)

    def _export(self):
        if self.item is None or self.item.filled() == 0:
            return
        fmt = self.fmt.currentText()
        ext = ".png" if fmt == "PNG" else ".jpg"
        os.makedirs(OUTPUT_DIR, exist_ok=True)
        default = os.path.join(OUTPUT_DIR, "photobooth" + ext)
        save_path, _ = QFileDialog.getSaveFileName(
            self, "Lưu ảnh", default,
            "PNG Image (*.png)" if fmt == "PNG" else "JPEG Image (*.jpg)"
        )
        if not save_path:
            return
        img = render_item(self.item, fmt)
        if img is None:
            QMessageBox.critical(self, "Lỗi", "Không thể tạo ảnh.")
            return
        ok = img.save(save_path, fmt, -1 if fmt == "PNG" else 95)
        if ok:
            QMessageBox.information(self, "Thành công", f"Đã lưu:\n{save_path}")
        else:
            QMessageBox.critical(self, "Lỗi", "Không thể lưu file.")


# ──────────────────────────────────────────────
# Mode B — batch
# ──────────────────────────────────────────────
ORDER_ROLE = Qt.ItemDataRole.UserRole + 1


class PhotoDelegate(QStyledItemDelegate):
    """Draws a selection border + order-number badge on chosen thumbnails."""
    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        order = index.data(ORDER_ROLE)
        if not order:
            return
        r = option.rect
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        # highlight border
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(ACCENT), 3))
        painter.drawRoundedRect(QRectF(r.adjusted(3, 3, -3, -3)), 5, 5)
        # numbered badge
        d = max(20, min(34, r.width() // 4))
        bx, by = r.left() + 7, r.top() + 7
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(ACCENT))
        painter.drawEllipse(bx, by, d, d)
        f = painter.font()
        f.setBold(True)
        f.setPixelSize(int(d * 0.55))
        painter.setFont(f)
        painter.setPen(QColor("white"))
        painter.drawText(QRect(bx, by, d, d), Qt.AlignmentFlag.AlignCenter, str(order))
        painter.restore()


class PhotoGrid(QListWidget):
    """Thumbnail grid (COLS per row). Click toggles an ORDERED selection;
    each chosen photo shows its order number. That order drives PTB grouping."""
    COLS = 8
    orderChanged = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setFlow(QListView.Flow.LeftToRight)
        self.setWrapping(True)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setUniformItemSizes(True)
        self.setSpacing(0)
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.setItemDelegate(PhotoDelegate())
        self.setStyleSheet(
            "QListWidget { background:#2a2a2a; border:1px solid #444; border-radius:4px; }"
            "QListWidget::item { margin:2px; }"
        )
        self.order: list[int] = []          # row indices, in click order
        self.itemClicked.connect(self._on_click)

    def _on_click(self, item):
        row = self.row(item)
        if row in self.order:
            self.order.remove(row)
        else:
            self.order.append(row)
        self._refresh_badges()

    def select_all(self):
        self.order = list(range(self.count()))
        self._refresh_badges()

    def clear_order(self):
        self.order = []
        self._refresh_badges()

    def _refresh_badges(self):
        pos = {row: i + 1 for i, row in enumerate(self.order)}
        for row in range(self.count()):
            self.item(row).setData(ORDER_ROLE, pos.get(row))
        self.viewport().update()
        self.orderChanged.emit()

    def ordered_rows(self) -> list[int]:
        return list(self.order)

    def relayout(self):
        vw = self.viewport().width()
        cell = max(48, vw // self.COLS)
        self.setGridSize(QSize(cell, cell))
        self.setIconSize(QSize(cell - 10, cell - 10))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.relayout()


class OverviewTile(QToolButton):
    activated = pyqtSignal(int)
    PAD = 14          # horizontal padding inside tile (border + margin)
    TEXT_H = 26       # space for the label under the icon

    def __init__(self, index: int):
        super().__init__()
        self.index = index
        self._pm: QPixmap | None = None
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        self.clicked.connect(lambda: self.activated.emit(self.index))

    def set_content(self, pixmap: QPixmap, label: str, warn: bool):
        self._pm = pixmap
        self.setIcon(QIcon(pixmap))
        self.setText(label)
        border = "#d48a00" if warn else "#555"
        self.setStyleSheet(
            f"QToolButton {{ border:2px solid {border}; background:#3a3a3a;"
            f"border-radius:6px; color:#ddd; font-size:11px; padding-top:4px; }}"
            "QToolButton:hover { border-color:#88ccff; }"
        )

    def apply_width(self, tile_w: int):
        icon_w = max(60, tile_w - self.PAD)
        icon_h = int(icon_w * STRIP_ASPECT)
        self.setIconSize(QSize(icon_w, icon_h))
        self.setFixedSize(tile_w, icon_h + self.TEXT_H + self.PAD)


class OverviewHolder(QWidget):
    """Container that resizes its tiles so OV_COLS of them fill the width."""
    def __init__(self):
        super().__init__()
        self.setStyleSheet("background:#222;")
        self.grid = QGridLayout(self)
        self.grid.setSpacing(10)
        self.grid.setContentsMargins(10, 10, 10, 10)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.tiles: list[OverviewTile] = []

    def resize_tiles(self):
        if not self.tiles:
            return
        m = self.grid.contentsMargins()
        sp = self.grid.spacing()
        avail = self.width() - m.left() - m.right() - sp * (OV_COLS - 1)
        tw = max(120, avail // OV_COLS)
        for t in self.tiles:
            t.apply_width(tw)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.resize_tiles()


class ModeB(QWidget):
    def __init__(self):
        super().__init__()
        self.photos: list[str] = []
        self.items: list[PtbItem] = []
        self._editing_index = -1

        self.stack = QStackedWidget()
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(self.stack)

        self.stack.addWidget(self._build_setup())     # 0
        self.stack.addWidget(self._build_overview())   # 1
        self.stack.addWidget(self._build_editor())     # 2

    # ── setup page ──────────────────────────────
    def _build_setup(self) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)

        # frames (multi)
        left = QWidget()
        left.setFixedWidth(400)
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        t1 = QLabel("1. Chọn khung (xoay vòng)")
        t1.setStyleSheet("color:#ccc; font-weight:bold;")
        lv.addWidget(t1)
        self.frame_gallery = FrameGallery(multi=True)
        self.frame_gallery.selectionChanged.connect(self._update_setup_state)
        lv.addWidget(self.frame_gallery)
        h.addWidget(left)

        # photos list
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(8)

        self.lbl_photos_title = QLabel("2. Nhập ảnh (bấm chọn ảnh theo thứ tự ghép)")
        self.lbl_photos_title.setStyleSheet("color:#ccc; font-weight:bold;")
        rv.addWidget(self.lbl_photos_title)

        bar = QHBoxLayout()
        b_add = QPushButton("➕ Thêm ảnh")
        b_add.clicked.connect(self._add_photos)
        b_add.setStyleSheet(btn_style(ACCENT))
        b_all = QPushButton("Chọn tất cả")
        b_all.clicked.connect(self._select_all_photos)
        b_all.setStyleSheet(btn_style("#555"))
        b_none = QPushButton("Bỏ chọn")
        b_none.clicked.connect(lambda: self.photo_list.clear_order())
        b_none.setStyleSheet(btn_style("#555"))
        bar.addWidget(b_add)
        bar.addWidget(b_all)
        bar.addWidget(b_none)
        bar.addStretch()
        b_rm = QPushButton("Xoá ảnh đã chọn")
        b_rm.clicked.connect(self._remove_selected)
        b_rm.setStyleSheet(btn_style("#555"))
        b_clear = QPushButton("Xoá hết")
        b_clear.clicked.connect(self._clear_photos)
        b_clear.setStyleSheet(btn_style("#555"))
        bar.addWidget(b_rm)
        bar.addWidget(b_clear)
        rv.addLayout(bar)

        self.photo_list = PhotoGrid()
        self.photo_list.orderChanged.connect(self._update_setup_state)
        rv.addWidget(self.photo_list, stretch=1)

        self.setup_info = QLabel("")
        self.setup_info.setStyleSheet("color:#aaa;")
        rv.addWidget(self.setup_info)

        self.btn_generate = QPushButton("Tạo PTB →")
        self.btn_generate.setFixedHeight(40)
        self.btn_generate.setEnabled(False)
        self.btn_generate.clicked.connect(self._generate)
        self.btn_generate.setStyleSheet(btn_style(GREEN))
        rv.addWidget(self.btn_generate)

        h.addWidget(right, stretch=1)
        return w

    def _add_photos(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Chọn ảnh (thứ tự chọn = thứ tự ghép)",
            last_photo_dir(),
            "Ảnh (*.jpg *.jpeg *.png *.bmp *.webp *.tiff)"
        )
        if not paths:
            return
        remember_photo_dir(paths[0])

        # loading thumbnails for many photos can take a moment
        prog = QProgressDialog("Đang nạp ảnh...", "Huỷ", 0, len(paths), self)
        prog.setWindowModality(Qt.WindowModality.WindowModal)
        prog.setMinimumDuration(0)
        added = 0
        for i, p in enumerate(paths):
            if prog.wasCanceled():
                break
            prog.setValue(i)
            prog.setLabelText(f"Đang nạp ảnh {i+1}/{len(paths)}...")
            QApplication.processEvents()
            self.photos.append(p)
            item = QListWidgetItem()
            item.setToolTip(f"{len(self.photos)}. {os.path.basename(p)}")
            icon = photo_thumb(p, 150)
            if icon:
                item.setIcon(icon)
            self.photo_list.addItem(item)
            added += 1
        prog.setValue(len(paths))

        self.photo_list.relayout()
        self._renumber()
        self._update_setup_state()
        QMessageBox.information(
            self, "Đã thêm ảnh",
            f"Đã thêm {added} ảnh.\nTổng cộng: {len(self.photos)} ảnh.")

    def _clear_photos(self):
        self.photos.clear()
        self.photo_list.clear()
        self.photo_list.order = []
        self._update_setup_state()

    def _select_all_photos(self):
        self.photo_list.select_all()   # order = 1..N front to back

    def _remove_selected(self):
        rows = sorted(self.photo_list.ordered_rows(), reverse=True)
        if not rows:
            QMessageBox.information(self, "Chưa chọn",
                                    "Hãy bấm chọn ảnh cần xoá trước.")
            return
        for r in rows:
            del self.photos[r]
            self.photo_list.takeItem(r)
        self.photo_list.clear_order()
        self._renumber()
        self._update_setup_state()

    def _renumber(self):
        for i in range(self.photo_list.count()):
            self.photo_list.item(i).setToolTip(
                f"{os.path.basename(self.photos[i])}")

    def _update_setup_state(self):
        n = len(self.photos)
        sel = len(self.photo_list.ordered_rows())
        f = len(self.frame_gallery.selected)
        ptbs = (sel + SLOTS_PER_PTB - 1) // SLOTS_PER_PTB
        rem = sel % SLOTS_PER_PTB
        self.lbl_photos_title.setText(
            f"2. Nhập ảnh — 📷 {n} ảnh · ✅ đã chọn {sel}")
        msg = f"Đã chọn {sel}/{n} ảnh · {f} khung → {ptbs} PTB"
        if rem:
            msg += f"  (PTB cuối chỉ có {rem} ảnh)"
        self.setup_info.setText(msg)
        self.btn_generate.setEnabled(sel > 0 and f > 0)

    def _generate(self):
        # photos to use = the user's ordered selection
        chosen = [self.photos[r] for r in self.photo_list.ordered_rows()]
        if not chosen:
            QMessageBox.warning(self, "Chưa chọn ảnh",
                                "Hãy bấm chọn ảnh (theo thứ tự) trước khi tạo PTB.\n"
                                "Hoặc bấm 'Chọn tất cả'.")
            return

        frames = list(self.frame_gallery.selected)
        # validate frames & cache window detection
        valid = []
        prog = QProgressDialog("Phân tích khung...", None, 0, len(frames), self)
        prog.setWindowModality(Qt.WindowModality.WindowModal)
        prog.setMinimumDuration(0)
        for i, fp in enumerate(frames):
            prog.setValue(i)
            QApplication.processEvents()
            wins = fu.detect_windows(fp)
            if len(wins) >= 2:
                valid.append((fp, wins))
        prog.setValue(len(frames))
        if not valid:
            QMessageBox.warning(self, "Lỗi", "Không có khung hợp lệ (cần ≥2 ô trong suốt).")
            return

        self.items = []
        for gi, start in enumerate(range(0, len(chosen), SLOTS_PER_PTB)):
            frame_path, wins = valid[gi % len(valid)]
            item = PtbItem(frame_path, wins, len(wins))
            chunk = chosen[start:start + len(wins)]
            for si, ph in enumerate(chunk):
                item.slots[si].path = ph
            self.items.append(item)

        self._populate_overview()
        self.stack.setCurrentIndex(1)

    # ── overview page ───────────────────────────
    def _build_overview(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)

        bar = QHBoxLayout()
        back = QPushButton("← Sửa danh sách")
        back.clicked.connect(lambda: self.stack.setCurrentIndex(0))
        back.setStyleSheet(btn_style("#555"))
        bar.addWidget(back)
        self.overview_info = QLabel("")
        self.overview_info.setStyleSheet("color:#ccc; font-weight:bold;")
        bar.addWidget(self.overview_info)
        bar.addStretch()
        bar.addWidget(QLabel("Định dạng:"))
        self.batch_fmt = QComboBox()
        self.batch_fmt.addItems(["PNG", "JPG"])
        self.batch_fmt.setFixedWidth(80)
        self.batch_fmt.setStyleSheet(
            "QComboBox { background:#3a3a3a; color:white; border:1px solid #555;"
            "padding:4px 8px; border-radius:4px; }"
            "QComboBox QAbstractItemView { background:#3a3a3a; color:white; }"
        )
        bar.addWidget(self.batch_fmt)
        b_export = QPushButton("💾 Xuất tất cả")
        b_export.setFixedHeight(38)
        b_export.clicked.connect(self._export_all)
        b_export.setStyleSheet(btn_style(GREEN))
        bar.addWidget(b_export)
        v.addLayout(bar)

        hint = QLabel("Khung vàng = PTB còn ô trống. Bấm vào một PTB để chỉnh sửa.")
        hint.setStyleSheet("color:#888; font-size:11px;")
        v.addWidget(hint)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border:none; background:#222; }")
        self.ov_holder = OverviewHolder()
        scroll.setWidget(self.ov_holder)
        v.addWidget(scroll, stretch=1)

        self._ov_tiles: list[OverviewTile] = []
        return w

    def _populate_overview(self):
        # clear
        for t in self._ov_tiles:
            t.setParent(None)
        self._ov_tiles.clear()

        prog = QProgressDialog("Tạo bản xem trước...", None, 0, len(self.items), self)
        prog.setWindowModality(Qt.WindowModality.WindowModal)
        prog.setMinimumDuration(0)
        for i, item in enumerate(self.items):
            prog.setValue(i)
            QApplication.processEvents()
            tile = OverviewTile(i)
            tile.activated.connect(self._edit_item)
            pix = self._thumb_for(item)
            tile.set_content(pix, f"PTB {i+1}", item.is_partial())
            self._ov_tiles.append(tile)
            self.ov_holder.grid.addWidget(tile, i // OV_COLS, i % OV_COLS)
        prog.setValue(len(self.items))
        self.ov_holder.tiles = self._ov_tiles
        self.ov_holder.resize_tiles()
        self.overview_info.setText(f"{len(self.items)} PTB")

    def _thumb_for(self, item: PtbItem) -> QPixmap:
        w, h = OV_MASTER_W, int(OV_MASTER_W * STRIP_ASPECT)
        img = render_item(item, "PNG")
        if img is None:
            pm = QPixmap(w, h)
            pm.fill(Qt.GlobalColor.darkGray)
            return pm
        return QPixmap.fromImage(img).scaled(
            w, h,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )

    # ── editor page ─────────────────────────────
    def _build_editor(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)

        bar = QHBoxLayout()
        back = QPushButton("← Về tổng quan")
        back.clicked.connect(self._back_to_overview)
        back.setStyleSheet(btn_style("#555"))
        bar.addWidget(back)
        self.editor_title = QLabel("")
        self.editor_title.setStyleSheet("color:#ccc; font-weight:bold;")
        bar.addWidget(self.editor_title)
        bar.addStretch()
        v.addLayout(bar)

        self.b_editor = StripEditor()
        v.addWidget(self.b_editor, stretch=1)
        return w

    def _edit_item(self, index: int):
        self._editing_index = index
        self.editor_title.setText(f"Đang sửa PTB {index + 1}")
        self.b_editor.load_item(self.items[index])
        self.stack.setCurrentIndex(2)

    def _back_to_overview(self):
        # refresh just the edited tile
        idx = self._editing_index
        if 0 <= idx < len(self._ov_tiles):
            item = self.items[idx]
            self._ov_tiles[idx].set_content(
                self._thumb_for(item), f"PTB {idx+1}", item.is_partial())
            self.ov_holder.resize_tiles()
        self.b_editor.clear()
        self.stack.setCurrentIndex(1)

    # ── batch export ────────────────────────────
    def _export_all(self):
        if not self.items:
            return
        folder = QFileDialog.getExistingDirectory(
            self, "Chọn thư mục lưu", OUTPUT_DIR if os.path.isdir(OUTPUT_DIR) else BASE)
        if not folder:
            return
        fmt = self.batch_fmt.currentText()
        ext = ".png" if fmt == "PNG" else ".jpg"

        prog = QProgressDialog("Đang xuất...", "Huỷ", 0, len(self.items), self)
        prog.setWindowModality(Qt.WindowModality.WindowModal)
        prog.setMinimumDuration(0)
        saved = 0
        failed = []
        for i, item in enumerate(self.items):
            if prog.wasCanceled():
                break
            prog.setValue(i)
            prog.setLabelText(f"Đang xuất PTB {i+1}/{len(self.items)}...")
            QApplication.processEvents()
            img = render_item(item, fmt)
            name = f"PTB_{i+1:03d}{ext}"
            out = os.path.join(folder, name)
            if img is not None and img.save(out, fmt, -1 if fmt == "PNG" else 95):
                saved += 1
            else:
                failed.append(name)
        prog.setValue(len(self.items))

        msg = f"Đã xuất {saved}/{len(self.items)} PTB vào:\n{folder}"
        if failed:
            msg += f"\n\nLỗi: {', '.join(failed)}"
        QMessageBox.information(self, "Hoàn tất", msg)


# ──────────────────────────────────────────────
# Main window
# ──────────────────────────────────────────────
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Photobooth Strip Composer")
        self.setMinimumSize(1100, 720)
        self.resize(1320, 820)
        self._apply_theme()

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(8)

        # mode switch
        switch = QHBoxLayout()
        self.btn_mode_a = QPushButton("📷  Ghép từng PTB")
        self.btn_mode_b = QPushButton("🗂  Ghép nhiều PTB")
        for b in (self.btn_mode_a, self.btn_mode_b):
            b.setFixedHeight(40)
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_mode_a.clicked.connect(lambda: self._set_mode(0))
        self.btn_mode_b.clicked.connect(lambda: self._set_mode(1))
        switch.addWidget(self.btn_mode_a)
        switch.addWidget(self.btn_mode_b)
        switch.addStretch()
        root.addLayout(switch)

        self.pages = QStackedWidget()
        self.mode_a = ModeA()
        self.mode_b = ModeB()
        self.pages.addWidget(self.mode_a)
        self.pages.addWidget(self.mode_b)
        root.addWidget(self.pages, stretch=1)

        self._set_mode(0)

    def _set_mode(self, idx: int):
        self.pages.setCurrentIndex(idx)
        self.btn_mode_a.setChecked(idx == 0)
        self.btn_mode_b.setChecked(idx == 1)
        on = ("QPushButton { background:#0078d4; color:white; border:none;"
              "border-radius:6px; font-size:14px; font-weight:bold; }")
        off = ("QPushButton { background:#3a3a3a; color:#bbb; border:none;"
               "border-radius:6px; font-size:14px; }"
               "QPushButton:hover { background:#454545; }")
        self.btn_mode_a.setStyleSheet(on if idx == 0 else off)
        self.btn_mode_b.setStyleSheet(on if idx == 1 else off)

    def _apply_theme(self):
        self.setStyleSheet("""
            QMainWindow, QWidget { background:#1e1e1e; color:#ddd;
                font-family:'Segoe UI', Arial; }
            QLabel { color:#ddd; }
            QScrollBar:vertical { background:#2a2a2a; width:9px; border-radius:4px; }
            QScrollBar::handle:vertical { background:#555; border-radius:4px; min-height:20px; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0; }
        """)


if __name__ == "__main__":
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    os.makedirs(FRAMES_DIR, exist_ok=True)
    app = QApplication(sys.argv)
    app.setApplicationName("Photobooth Strip Composer")
    win = MainWindow()
    win.show()
    sys.exit(app.exec())
