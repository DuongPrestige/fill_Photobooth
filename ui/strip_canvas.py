import frame_utils as fu

from PyQt6.QtWidgets import QLabel, QSizePolicy
from PyQt6.QtCore import Qt, QRectF, pyqtSignal
from PyQt6.QtGui import QPixmap, QPainter, QColor, QPen, QTransform

from constants import ACCENT, ZOOM_MIN, ZOOM_MAX
from models import PtbItem, cached_frame


class StripCanvas(QLabel):
    """Interactive canvas: click to select slot, drag to pan, Ctrl+scroll to zoom."""
    slotSelected = pyqtSignal(int)  # slot index, or -1 when deselected

    def __init__(self):
        super().__init__()
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(360, 560)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._bg = "#000000"
        self._apply_bg()
        self.setText("Chọn khung để bắt đầu")

        self.item: PtbItem | None = None
        self._frame_img = None
        self._slot_imgs: list = []
        self._sel = -1

        # display-to-frame coordinate mapping
        self._scale = 1.0
        self._ox = 0.0
        self._oy = 0.0

        self._drag = None
        self._drag_dx0 = 0.0
        self._drag_dy0 = 0.0

    def _apply_bg(self):
        txt = "#888" if self._bg != "#ffffff" else "#666"
        self.setStyleSheet(
            f"background:{self._bg}; border:1px solid #444; color:{txt};")

    def set_bg(self, color: str):
        self._bg = color
        self._apply_bg()

    # ── load / clear ─────────────────────────────────────────────────────────
    def load_item(self, item: PtbItem):
        self.item = item
        self._frame_img = cached_frame(item.frame_path)
        self._slot_imgs = [
            fu.load_image(s.path) if s.path else None
            for s in item.slots
        ]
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

    # ── rendering ────────────────────────────────────────────────────────────
    def _build_slot_dicts(self):
        return [
            {"image": img, "zoom": s.zoom, "dx": s.dx, "dy": s.dy}
            if img is not None else None
            for s, img in zip(self.item.slots, self._slot_imgs)
        ]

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

        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        xform = QTransform().scale(self._scale, self._scale)
        for i, win in enumerate(self.item.windows):
            x0, y0, x1, y1 = win.bounds()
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
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(xform.map(win.clip_path()))
            if empty:
                p.setPen(QColor(255, 200, 60))
                p.drawText(r, Qt.AlignmentFlag.AlignCenter, f"Ô {i+1}\n(trống)")
        p.end()

        self.setPixmap(pix)

    # ── coordinate helpers ────────────────────────────────────────────────────
    def _widget_to_frame(self, pos) -> tuple[float, float]:
        return (pos.x() - self._ox) / self._scale, (pos.y() - self._oy) / self._scale

    def _slot_at(self, fx: float, fy: float) -> int:
        # topmost shape wins (iterate in reverse so later/overlapping wins)
        for i in reversed(range(len(self.item.windows))):
            if self.item.windows[i].contains(fx, fy):
                return i
        return -1

    def clamp_slot(self, idx: int):
        """Keep zoom ≥ cover and pan within bounds so no empty space appears inside a slot."""
        s = self.item.slots[idx]
        img = self._slot_imgs[idx]
        if img is None:
            return
        x0, y0, x1, y1 = self.item.windows[idx].bounds()
        ww, wh = x1 - x0, y1 - y0
        pw, ph = img.width(), img.height()
        base = max(ww / pw, wh / ph)
        s.zoom = max(ZOOM_MIN, min(ZOOM_MAX, s.zoom))
        sw, sh = pw * base * s.zoom, ph * base * s.zoom
        half_x = max(0.0, (sw - ww) / 2.0)
        half_y = max(0.0, (sh - wh) / 2.0)
        s.dx = max(-half_x, min(half_x, s.dx))
        s.dy = max(-half_y, min(half_y, s.dy))

    # ── events ────────────────────────────────────────────────────────────────
    def mousePressEvent(self, event):
        if self.item is None:
            return
        fx, fy = self._widget_to_frame(event.pos())
        idx = self._slot_at(fx, fy)
        if idx != self._sel:
            self._sel = idx
            self.slotSelected.emit(idx)
            self._render()
        if (event.button() == Qt.MouseButton.LeftButton
                and idx >= 0 and self.item.slots[idx].path):
            self._drag = event.pos()
            self._drag_dx0 = self.item.slots[idx].dx
            self._drag_dy0 = self.item.slots[idx].dy
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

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
            self.slotSelected.emit(self._sel)
            event.accept()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._render()
