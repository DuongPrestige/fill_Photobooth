import frame_utils as fu
import math

from PyQt6.QtWidgets import QLabel, QSizePolicy
from PyQt6.QtCore import Qt, QRectF, pyqtSignal
from PyQt6.QtGui import QPixmap, QPainter, QColor, QPen, QTransform, QImage

from constants import ACCENT, ZOOM_MIN, ZOOM_MAX
from models import PtbItem, Slot, cached_frame, set_manual_regions
from ui.region_edit import RegionEditMixin
from ui.viewport_zoom import ViewportZoomMixin


class StripCanvas(ViewportZoomMixin, RegionEditMixin, QLabel):
    """Interactive canvas for composing a strip.

    Two modes (toggled by StripEditor via set_region_mode):
      - photo mode (default): click a slot, drag to pan, Ctrl+scroll to zoom.
      - region mode: add/move/resize/delete fill regions (RegionEditMixin).
        Region edits auto-save to the frame and keep windows/slots parallel.
    """
    slotSelected = pyqtSignal(int)  # slot index, or -1 when deselected
    focusChanged = pyqtSignal(int)  # slot đang phóng to, hoặc -1
    compareChanged = pyqtSignal(bool)  # bật/tắt so sánh gốc / làm nét
    A4_PREVIEW_MAX_DIM = 1200
    FOCUS_PREVIEW_MAX_DIM = 2600    # ảnh nét hơn khi phóng to 1 ô
    FOCUS_MARGIN = 0.92

    def __init__(self):
        super().__init__()
        self._init_region_edit()
        self._init_viewport()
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

        # phóng to 1 ô (focus): bấm vào ô → ô đó lấp đầy khung nhìn, đúng tỉ lệ
        self.focus_on_click = False
        self._focus = -1
        self._focus_img = None
        self._focus_orig_img = None

        # so sánh gốc / làm nét: chia đôi khung nhìn (trái gốc, phải làm nét)
        self._compare = False
        self._orig_imgs: list = []
        # ô đang làm nét AI: idx → % (vẽ lớp phủ tiến trình)
        self._busy: dict[int, float] = {}

        # display-to-frame coordinate mapping
        self._scale = 1.0
        self._ox = 0.0
        self._oy = 0.0

        # photo-slot drag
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
        self._render()   # widget-sized pixmap fills with _bg, so re-render to apply

    def set_region_mode(self, on: bool):
        """Switch between photo editing (False) and region editing (True)."""
        self._region_mode = on
        if on:
            self._drop_focus()
        self._reset_interaction()
        if on:
            self.setFocus()       # so polygon keyboard editing works
        self._render()

    # ── load / clear ─────────────────────────────────────────────────────────
    def load_item(self, item: PtbItem):
        self.item = item
        if item.frame_path:
            self._frame_img = cached_frame(item.frame_path)
        elif getattr(item, "canvas_size", None):
            w, h = item.canvas_size
            self._frame_img = QImage(w, h, QImage.Format.Format_ARGB32)
            self._frame_img.fill(Qt.GlobalColor.white)
        else:
            self._frame_img = None
        self._slot_imgs = self._load_imgs(original=False)
        self._orig_imgs = self._load_imgs(original=True) if self._compare else []
        self._busy = {}
        self._sel = -1
        self._drop_focus()
        self._reset_interaction()
        self.setText("")
        self._render()

    def clear(self):
        self.item = None
        self._frame_img = None
        self._slot_imgs = []
        self._orig_imgs = []
        self._busy = {}
        self._sel = -1
        self._drop_focus()
        self._reset_interaction()
        self.setText("Chọn khung để bắt đầu")
        self.setPixmap(QPixmap())

    # ── nạp ảnh xem trước (bản làm nét nếu có / ảnh gốc khi so sánh) ─────────
    def _preview_dim(self) -> int:
        return self.A4_PREVIEW_MAX_DIM if getattr(self.item, "canvas_size", None) else 1800

    def _slot_img(self, s: Slot, original: bool, max_dim: int):
        src = s.path if original else s.source_path()
        return fu.load_image_preview(src, max_dim) if src else None

    def _load_imgs(self, original: bool) -> list:
        dim = self._preview_dim()
        return [self._slot_img(s, original, dim) for s in self.item.slots]

    def reload_slot_image(self, idx: int):
        s = self.item.slots[idx]
        self._slot_imgs[idx] = self._slot_img(s, False, self._preview_dim())
        if self._compare and idx < len(self._orig_imgs):
            self._orig_imgs[idx] = self._slot_img(s, True, self._preview_dim())
        if idx == self._focus:
            self._load_focus_img()
        self._render()

    # ── so sánh gốc / làm nét + lớp phủ tiến trình ───────────────────────────
    @property
    def comparing(self) -> bool:
        return self._compare

    def set_compare(self, on: bool):
        self._compare = bool(on) and self.item is not None
        if self._compare:
            self._orig_imgs = self._load_imgs(original=True)
            if self._focus >= 0:
                self._load_focus_img()
        else:
            self._orig_imgs = []
            self._focus_orig_img = None
        self._drag = None
        self._render()
        self.compareChanged.emit(self._compare)

    def set_busy(self, idx: int, pct: float | None):
        """Đánh dấu ô idx đang làm nét (pct 0..100) hoặc xong (None)."""
        if pct is None:
            self._busy.pop(idx, None)
        else:
            self._busy[idx] = pct
        self._render()

    def mark_busy(self, idx: int, pct: float = -1):
        """Như set_busy nhưng không vẽ lại (gọi _render sau khi đánh dấu nhiều ô)."""
        self._busy[idx] = pct

    def clear_busy(self, idx: int | None = None):
        if idx is None:
            self._busy.clear()
        else:
            self._busy.pop(idx, None)

    @property
    def selected(self) -> int:
        return self._sel

    def select_slot(self, idx: int):
        self._sel = idx
        self._render()
        self.slotSelected.emit(idx)

    # ── phóng to 1 ô ────────────────────────────────────────────────────────
    @property
    def focused(self) -> int:
        return self._focus

    def _load_focus_img(self):
        s = self.item.slots[self._focus] if self._focus >= 0 else None
        dim = self.FOCUS_PREVIEW_MAX_DIM
        self._focus_img = self._slot_img(s, False, dim) if s is not None else None
        self._focus_orig_img = (self._slot_img(s, True, dim)
                                if s is not None and self._compare else None)

    def _drop_focus(self):
        """Bỏ phóng to không vẽ lại (load/clear/sửa vùng) nhưng vẫn báo cho editor."""
        was = self._focus
        self._focus = -1
        self._focus_img = None
        self._focus_orig_img = None
        if was >= 0:
            self.focusChanged.emit(-1)

    def set_focus(self, idx: int):
        """Phóng to ô idx lấp đầy khung nhìn (-1 = xem cả tờ)."""
        if self.item is None or not (-1 <= idx < len(self.item.slots)):
            return
        self._focus = idx
        self._load_focus_img()
        if idx >= 0 and idx != self._sel:
            self._sel = idx
            self.slotSelected.emit(idx)
        self._drag = None
        self._render()
        self.focusChanged.emit(idx)

    def step_focus(self, delta: int):
        """Chuyển sang ô trước/sau (bỏ qua ô trống) khi đang phóng to."""
        if self.item is None or self._focus < 0:
            return
        n = len(self.item.slots)
        i = self._focus
        for _ in range(n):
            i = (i + delta) % n
            if self.item.slots[i].path:
                self.set_focus(i)
                return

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
        if self._compare:
            self._orig_imgs.append(None)

    def _on_region_removed(self, idx):
        self.item.windows.pop(idx)
        self.item.slots.pop(idx)
        self._slot_imgs.pop(idx)
        if idx < len(self._orig_imgs):
            self._orig_imgs.pop(idx)

    def _on_region_mutated(self):
        # geometry changed → refit any photos, then auto-save to the frame
        for i in range(len(self.item.slots)):
            self.clamp_slot(i)
        if self.item.frame_path:
            set_manual_regions(self.item.frame_path, self.item.windows)
        self._render()

    # ── rendering ────────────────────────────────────────────────────────────
    def _build_slot_dicts(self, imgs: list | None = None):
        imgs = self._slot_imgs if imgs is None else imgs
        return [s.render_dict(img) for s, img in zip(self.item.slots, imgs)]

    # viewport zoom/pan (reset_view, _clamp_view_pan) comes from ViewportZoomMixin

    def _widget_to_frame(self, pos) -> tuple[float, float]:
        # khi so sánh, nửa trái là bản sao của nửa phải → dời về cùng toạ độ
        x = pos.x()
        if self._compare and not self._region_mode and x < self.width() // 2:
            x += self.width() // 2
        return (x - self._ox) / self._scale, (pos.y() - self._oy) / self._scale

    def _render(self):
        if self.item is None or self._frame_img is None:
            return
        ww, wh = self.width(), self.height()
        if self._compare and not self._region_mode:
            half = max(1, ww // 2)
            left, *_ = self._compose_view(half, wh, original=True)
            right, sc, ox, oy = self._compose_view(half, wh, original=False)
            pix = QPixmap(ww, wh)
            pix.fill(QColor(self._bg))
            p = QPainter(pix)
            p.drawPixmap(0, 0, left)
            p.drawPixmap(half, 0, right)
            p.setPen(QPen(QColor(ACCENT), 2))
            p.drawLine(half, 0, half, wh)
            for x, label in ((0, "ẢNH GỐC"), (half, "LÀM NÉT AI")):
                p.fillRect(QRectF(x + 8, wh - 34, 130, 26), QColor(0, 0, 0, 170))
                p.setPen(QColor("white"))
                p.drawText(QRectF(x + 8, wh - 34, 130, 26),
                           Qt.AlignmentFlag.AlignCenter, label)
            p.end()
            self._scale, self._ox, self._oy = sc, ox + half, oy
        else:
            pix, self._scale, self._ox, self._oy = self._compose_view(ww, wh, original=False)
        self.setPixmap(pix)

    def _compose_view(self, ww: int, wh: int, original: bool):
        """Vẽ cả tờ (hoặc ô đang phóng to) vào pixmap ww×wh.
        Trả về (pixmap, scale, ox, oy) — mapping frame→pixmap này."""
        if self._focus >= 0 and not self._region_mode:
            return self._compose_focus(ww, wh, original)
        imgs = self._orig_imgs if original else self._slot_imgs
        fw, fh = self._frame_img.width(), self._frame_img.height()
        fit_scale = min(ww / fw, wh / fh) * 0.97
        scale = fit_scale * self._view_zoom
        disp_w = max(1, int(fw * scale))
        disp_h = max(1, int(fh * scale))
        self._clamp_view_pan(disp_w, disp_h, ww, wh)
        ox = (ww - disp_w) / 2 + self._view_pan_x
        oy = (wh - disp_h) / 2 + self._view_pan_y

        if self.item.frame_path:
            composed = fu.compose_strip(
                self._frame_img, self.item.windows, self._build_slot_dicts(imgs), "PNG"
            )
            strip_pix = QPixmap.fromImage(composed).scaled(
                disp_w, disp_h,
                Qt.AspectRatioMode.IgnoreAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        else:
            composed = fu.compose_canvas_scaled(
                (fw, fh), (disp_w, disp_h),
                self.item.windows, self._build_slot_dicts(imgs), "PNG"
            )
            strip_pix = QPixmap.fromImage(composed)

        # render everything into a widget-sized pixmap so overlays draw at the
        # correct position regardless of view pan / zoom
        pix = QPixmap(ww, wh)
        pix.fill(QColor(self._bg))
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.drawPixmap(int(ox), int(oy), strip_pix)
        p.save()
        p.translate(ox, oy)
        if self._region_mode:
            self._paint_regions(p, scale)
        else:
            self._paint_slot_outlines(p, scale)
            if not original:
                self._paint_busy(p, scale)
        p.restore()
        p.end()
        return pix, scale, ox, oy

    def _compose_focus(self, ww: int, wh: int, original: bool):
        """Vẽ riêng ô đang phóng to, lấp đầy pixmap, đúng tỉ lệ ô in."""
        idx = self._focus
        win = self.item.windows[idx]
        x0, y0, x1, y1 = win.bounds()
        sw, sh = max(1.0, x1 - x0), max(1.0, y1 - y0)
        scale = min(ww / sw, wh / sh) * self.FOCUS_MARGIN
        ox = (ww - sw * scale) / 2 - x0 * scale
        oy = (wh - sh * scale) / 2 - y0 * scale

        pix = QPixmap(ww, wh)
        pix.fill(QColor(self._bg))
        p = QPainter(pix)
        p.setRenderHints(QPainter.RenderHint.Antialiasing
                         | QPainter.RenderHint.SmoothPixmapTransform)
        p.translate(ox, oy)
        p.scale(scale, scale)
        p.save()
        p.setClipPath(win.clip_path())
        p.fillRect(QRectF(x0, y0, sw, sh), QColor("white"))
        p.restore()
        if original:
            img = self._focus_orig_img or (self._orig_imgs[idx] if idx < len(self._orig_imgs) else None)
        else:
            img = self._focus_img or self._slot_imgs[idx]
        fu.draw_slots(p, [win], [self.item.slots[idx].render_dict(img)])
        if self.item.frame_path:          # khung PNG phủ lên phần ô
            p.save()
            p.setClipRect(QRectF(x0, y0, sw, sh))
            p.drawImage(0, 0, self._frame_img)
            p.restore()
        p.resetTransform()
        p.setPen(QPen(QColor(ACCENT), 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(QTransform(scale, 0, 0, scale, ox, oy).map(win.clip_path()))
        if not original:
            p.translate(ox, oy)
            self._paint_busy(p, scale)
            p.resetTransform()
        if not self._compare:
            p.setPen(QColor(220, 220, 220))
            p.drawText(12, 22, f"Ô {idx + 1} — Esc / chuột phải / bấm ra ngoài: xem cả tờ · ← →: ô trước/sau")
        p.end()
        return pix, scale, ox, oy

    def _paint_busy(self, p, scale: float):
        """Lớp phủ tối + "✨ Đang làm nét xx%" trên các ô đang chạy AI."""
        for idx, pct in self._busy.items():
            if not (0 <= idx < len(self.item.windows)):
                continue
            x0, y0, x1, y1 = self.item.windows[idx].bounds()
            r = QRectF(x0 * scale, y0 * scale, (x1 - x0) * scale, (y1 - y0) * scale)
            p.fillRect(r, QColor(0, 0, 0, 140))
            p.setPen(QColor("white"))
            txt = "✨ Đang chờ…" if pct < 0 else f"✨ Đang làm nét\n{pct:.0f}%"
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, txt)

    def _paint_slot_outlines(self, p, scale: float):
        xform = QTransform().scale(scale, scale)
        for i, win in enumerate(self.item.windows):
            x0, y0, x1, y1 = win.bounds()
            r = QRectF(x0 * scale, y0 * scale,
                       (x1 - x0) * scale, (y1 - y0) * scale)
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

    # ── coordinate helpers (_widget_to_frame from ViewportZoomMixin) ──────────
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
        if s.rotation:
            rad = math.radians(s.rotation)
            c = abs(math.cos(rad))
            sn = abs(math.sin(rad))
            base = max((ww * c + wh * sn) / pw, (ww * sn + wh * c) / ph)
        else:
            base = max(ww / pw, wh / ph)
        s.zoom = max(ZOOM_MIN, min(ZOOM_MAX, s.zoom))
        sw, sh = pw * base * s.zoom, ph * base * s.zoom
        if s.rotation:
            rad = math.radians(s.rotation)
            c = abs(math.cos(rad))
            sn = abs(math.sin(rad))
            bw = sw * c + sh * sn
            bh = sw * sn + sh * c
        else:
            bw, bh = sw, sh
        half_x = max(0.0, (bw - ww) / 2.0)
        half_y = max(0.0, (bh - wh) / 2.0)
        s.dx = max(-half_x, min(half_x, s.dx))
        s.dy = max(-half_y, min(half_y, s.dy))

    # ── events (viewport nav from ViewportZoomMixin, then region/photo) ───────
    def mousePressEvent(self, event):
        if self._view_mouse_press(event):
            return
        if self.item is None:
            return
        if self._region_mode:
            self._region_mouse_press(event)
            return
        fx, fy = self._widget_to_frame(event.pos())
        idx = self._slot_at(fx, fy)
        if event.button() == Qt.MouseButton.RightButton and self.focus_on_click:
            if self._focus >= 0:                        # chuột phải lần nữa → cả tờ
                self.set_focus(-1)
            elif idx >= 0 and self.item.slots[idx].path:
                self.set_focus(idx)                     # chuột phải vào ô → phóng to
            return
        if self._focus >= 0 and idx != self._focus:     # bấm ra ngoài ô → cả tờ
            self.set_focus(-1)
            return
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
        if self._view_mouse_move(event):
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
        if self._view_mouse_release(event):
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
        if self._focus >= 0 and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            event.accept()
            return
        if self._view_wheel(event):          # Ctrl+Scroll → view zoom to cursor
            return
        if self._sel >= 0 and self.item and self.item.slots[self._sel].path:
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
        if self._focus >= 0:
            k = event.key()
            if k == Qt.Key.Key_Escape:
                self.set_focus(-1)
                return
        if self._compare and event.key() == Qt.Key.Key_Escape:
            self.set_compare(False)
            return
        if self._focus >= 0:
            k = event.key()
            if k in (Qt.Key.Key_Left, Qt.Key.Key_Right):
                self.step_focus(-1 if k == Qt.Key.Key_Left else 1)
                return
        if self._view_key_press(event):
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if self._view_key_release(event):
            return
        super().keyReleaseEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._render()
