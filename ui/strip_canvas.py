import frame_utils as fu

from PyQt6.QtWidgets import QLabel, QSizePolicy
from PyQt6.QtCore import Qt, QRectF, pyqtSignal
from PyQt6.QtGui import QPixmap, QPainter, QColor, QPen, QTransform

from constants import ACCENT, ZOOM_MIN, ZOOM_MAX
from models import PtbItem, Slot, cached_frame, set_manual_regions
from ui.region_edit import RegionEditMixin


class StripCanvas(RegionEditMixin, QLabel):
    """Interactive canvas for composing a strip.

    Two modes (toggled by StripEditor via set_region_mode):
      - photo mode (default): click a slot, drag to pan, Ctrl+scroll to zoom.
      - region mode: add/move/resize/delete fill regions (RegionEditMixin).
        Region edits auto-save to the frame and keep windows/slots parallel.
    """
    slotSelected = pyqtSignal(int)  # slot index, or -1 when deselected

    def __init__(self):
        super().__init__()
        self._init_region_edit()
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(360, 560)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._bg = "#000000"
        self._apply_bg()
        self.setText("Chọn khung để bắt đầu")

        self.item: PtbItem | None = None
        self._frame_img = None
        self._slot_imgs: list = []
        self._sel = -1
        self._region_mode = False

        # display-to-frame coordinate mapping
        self._scale = 1.0
        self._ox = 0.0
        self._oy = 0.0

        # photo-slot drag
        self._drag = None
        self._drag_dx0 = 0.0
        self._drag_dy0 = 0.0

        # canvas view zoom (Ctrl+Scroll to zoom, Ctrl+Space to fit, middle/Space+drag to pan)
        self._view_zoom = 1.0
        self._view_pan_x = 0.0
        self._view_pan_y = 0.0
        self._view_drag = None
        self._view_drag_pan0 = (0.0, 0.0)
        self._space_held = False

    def _apply_bg(self):
        txt = "#888" if self._bg != "#ffffff" else "#666"
        self.setStyleSheet(
            f"background:{self._bg}; border:1px solid #444; color:{txt};")

    def set_bg(self, color: str):
        self._bg = color
        self._apply_bg()
        self._render()   # widget-sized pixmap fills with _bg, so re-render to apply

    def set_region_mode(self, on: bool):
        """Switch between photo editing (False) and region editing (True)."""
        self._region_mode = on
        self._reset_interaction()
        if on:
            self.setFocus()       # so polygon keyboard editing works
        self._render()

    # ── load / clear ─────────────────────────────────────────────────────────
    def load_item(self, item: PtbItem):
        self.item = item
        self._frame_img = cached_frame(item.frame_path)
        self._slot_imgs = [
            fu.load_image(s.path) if s.path else None
            for s in item.slots
        ]
        self._sel = -1
        self._reset_interaction()
        self.setText("")
        self._render()

    def clear(self):
        self.item = None
        self._frame_img = None
        self._slot_imgs = []
        self._sel = -1
        self._reset_interaction()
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

    # ── region-edit hooks (regions == item.windows, parallel to slots) ─────────
    def _regions(self):
        return self.item.windows

    def _region_frame_size(self):
        return self._frame_img.width(), self._frame_img.height()

    def _region_selected(self):
        return self._sel

    def _set_region_selected(self, idx):
        if idx != self._sel:
            self._sel = idx
            self.slotSelected.emit(idx)

    def _on_region_added(self, shape):
        self.item.windows.append(shape)
        self.item.slots.append(Slot())
        self._slot_imgs.append(None)

    def _on_region_removed(self, idx):
        self.item.windows.pop(idx)
        self.item.slots.pop(idx)
        self._slot_imgs.pop(idx)

    def _on_region_mutated(self):
        # geometry changed → refit any photos, then auto-save to the frame
        for i in range(len(self.item.slots)):
            self.clamp_slot(i)
        if self.item.frame_path:
            set_manual_regions(self.item.frame_path, self.item.windows)
        self._render()

    # ── rendering ────────────────────────────────────────────────────────────
    def _build_slot_dicts(self):
        return [
            {"image": img, "zoom": s.zoom, "dx": s.dx, "dy": s.dy}
            if img is not None else None
            for s, img in zip(self.item.slots, self._slot_imgs)
        ]

    # ── canvas view zoom helpers ──────────────────────────────────────────────
    def reset_view(self):
        """Fit strip to widget (Ctrl+Space)."""
        self._view_zoom = 1.0
        self._view_pan_x = 0.0
        self._view_pan_y = 0.0
        self._render()

    def _clamp_view_pan(self, disp_w: int, disp_h: int, ww: int, wh: int):
        if disp_w <= ww:
            self._view_pan_x = 0.0
        else:
            limit = (disp_w - ww) / 2.0
            self._view_pan_x = max(-limit, min(limit, self._view_pan_x))
        if disp_h <= wh:
            self._view_pan_y = 0.0
        else:
            limit = (disp_h - wh) / 2.0
            self._view_pan_y = max(-limit, min(limit, self._view_pan_y))

    def _render(self):
        if self.item is None or self._frame_img is None:
            return
        fw, fh = self._frame_img.width(), self._frame_img.height()
        composed = fu.compose_strip(
            self._frame_img, self.item.windows, self._build_slot_dicts(), "PNG"
        )

        ww, wh = self.width(), self.height()
        fit_scale = min(ww / fw, wh / fh) * 0.97
        self._scale = fit_scale * self._view_zoom
        disp_w = max(1, int(fw * self._scale))
        disp_h = max(1, int(fh * self._scale))
        self._clamp_view_pan(disp_w, disp_h, ww, wh)
        self._ox = (ww - disp_w) / 2 + self._view_pan_x
        self._oy = (wh - disp_h) / 2 + self._view_pan_y

        strip_pix = QPixmap.fromImage(composed).scaled(
            disp_w, disp_h,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )

        # render everything into a widget-sized pixmap so overlays draw at the
        # correct position regardless of view pan / zoom
        pix = QPixmap(ww, wh)
        pix.fill(QColor(self._bg))
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.drawPixmap(int(self._ox), int(self._oy), strip_pix)
        p.save()
        p.translate(self._ox, self._oy)
        if self._region_mode:
            self._paint_regions(p, self._scale)
        else:
            self._paint_slot_outlines(p)
        p.restore()
        p.end()

        self.setPixmap(pix)

    def _paint_slot_outlines(self, p):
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
        if event.button() == Qt.MouseButton.MiddleButton or (
                event.button() == Qt.MouseButton.LeftButton and self._space_held):
            self._view_drag = event.pos()
            self._view_drag_pan0 = (self._view_pan_x, self._view_pan_y)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        if self.item is None:
            return
        if self._region_mode:
            self._region_mouse_press(event)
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
        if self._view_drag is not None:
            delta = event.pos() - self._view_drag
            self._view_pan_x = self._view_drag_pan0[0] + delta.x()
            self._view_pan_y = self._view_drag_pan0[1] + delta.y()
            self._render()
            return
        if self._region_mode:
            self._region_mouse_move(event)
            return
        if self._drag is not None and self._sel >= 0:
            delta = event.pos() - self._drag
            s = self.item.slots[self._sel]
            s.dx = self._drag_dx0 + delta.x() / self._scale
            s.dy = self._drag_dy0 + delta.y() / self._scale
            self.clamp_slot(self._sel)
            self._render()

    def mouseReleaseEvent(self, event):
        if self._view_drag is not None and (
                event.button() == Qt.MouseButton.MiddleButton or
                (event.button() == Qt.MouseButton.LeftButton and self._space_held)):
            self._view_drag = None
            self.setCursor(Qt.CursorShape.OpenHandCursor if self._space_held
                           else Qt.CursorShape.ArrowCursor)
            event.accept()
            return
        if self._region_mode:
            self._region_mouse_release(event)
            return
        self._drag = None
        self.setCursor(Qt.CursorShape.ArrowCursor)

    def mouseDoubleClickEvent(self, event):
        if self._region_mode:
            self._region_double_click(event)

    def wheelEvent(self, event):
        if self._region_mode:
            return
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            # Ctrl+Scroll → canvas view zoom toward cursor position
            factor = 1.15 if event.angleDelta().y() > 0 else 1.0 / 1.15
            pos = event.position()
            cx = pos.x() - self.width() / 2.0
            cy = pos.y() - self.height() / 2.0
            self._view_pan_x = cx + factor * (self._view_pan_x - cx)
            self._view_pan_y = cy + factor * (self._view_pan_y - cy)
            self._view_zoom = max(0.5, min(6.0, self._view_zoom * factor))
            self._render()
            event.accept()
        elif self._sel >= 0 and self.item and self.item.slots[self._sel].path:
            # plain scroll → photo zoom for selected slot
            s = self.item.slots[self._sel]
            s.zoom *= 1.1 if event.angleDelta().y() > 0 else 0.9
            self.clamp_slot(self._sel)
            self._render()
            self.slotSelected.emit(self._sel)
            event.accept()

    def keyPressEvent(self, event):
        if self._region_mode and self.item is not None and self._region_key(event):
            return
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                self.reset_view()
            else:
                self._space_held = True
                self.setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_held = False
            self._view_drag = None          # cancel any in-progress space-pan
            self.setCursor(Qt.CursorShape.ArrowCursor)
            event.accept()
            return
        super().keyReleaseEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._render()
