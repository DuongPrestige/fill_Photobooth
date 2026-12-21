import frame_utils as fu

from PyQt6.QtWidgets import QLabel, QSizePolicy
from PyQt6.QtCore import Qt, QRectF, QTimer, pyqtSignal
from PyQt6.QtGui import QPixmap, QPainter, QColor, QPen, QTransform

from constants import ACCENT, ZOOM_MIN, ZOOM_MAX
from models import PtbItem, Slot, cached_frame, set_manual_regions
from ui.region_edit import RegionEditMixin
from ui.viewport_zoom import ViewportZoomMixin
from ui.file_drop import mime_has_local_files, paths_from_mime


def paint_slot_outlines(p, windows, slots, scale: float, sel: int = -1,
                        drop: int | None = None, labels: bool = True,
                        only_empty: bool = False):
    """Vẽ viền ô (ô chọn xanh, ô trống nét đứt cam + nhãn, ô đích khi kéo thả tô xanh).
    Dùng chung: StripCanvas (khung nhìn) + ô xem trước A4 ở trang tổng quan.
    `p` đã translate tới gốc tờ; `scale` = px hiển thị / px tờ.
    drop: ô đích đang kéo thả (≥0), -1 = cả tờ (tô mọi ô trống), None = không kéo."""
    xform = QTransform().scale(scale, scale)
    for i, win in enumerate(windows):
        empty = slots[i].path is None
        if only_empty and not empty:
            continue
        x0, y0, x1, y1 = win.bounds()
        r = QRectF(x0 * scale, y0 * scale, (x1 - x0) * scale, (y1 - y0) * scale)
        target = drop is not None and (drop == i or (drop == -1 and empty))
        if target:
            p.fillRect(r, QColor(0, 120, 212, 80))
        if i == sel or target:
            pen = QPen(QColor(ACCENT), 3, Qt.PenStyle.SolidLine)
        elif empty:
            pen = QPen(QColor(255, 180, 0, 200), 2 if labels else 1, Qt.PenStyle.DashLine)
        else:
            pen = QPen(QColor(255, 255, 255, 60), 1, Qt.PenStyle.SolidLine)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(xform.map(win.clip_path()))
        if labels and (empty or target):
            p.setPen(QColor("white") if target else QColor(255, 200, 60))
            txt = f"⬇ Thả vào ô {i+1}" if target and drop == i else f"Ô {i+1}\n(trống)"
            p.drawText(r, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, txt)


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
    photosDropped = pyqtSignal(int, list, int)  # ô đích (-1 = điền ô trống), ảnh, số file bỏ qua
    slotSwapRequested = pyqtSignal(int, int)  # Alt+kéo ô a thả vào ô b
    slotActivated = pyqtSignal(int)         # double-click vào ô (photo mode)
    slotEdited = pyqtSignal(int)            # người dùng kéo / cuộn zoom ảnh trong ô
    A4_PREVIEW_MAX_DIM = 1200
    A4_PREVIEW_SHEET_DIM = 4200     # ô chiếm x% cạnh tờ → giải mã xem trước ~x%·4200 px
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
        self._drag_moved = False

        # kéo thả ảnh vào ô (file từ Explorer / dải ảnh) + Alt+kéo đổi chỗ 2 ô
        self.accept_photo_drops = False
        self.setAcceptDrops(True)
        self._drop_target: int | None = None     # None = không kéo; -1 = điền ô trống
        self._swap_src: int | None = None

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
        self._cancel_swap()
        if on:
            self.setFocus()       # so polygon keyboard editing works
        self._render()

    # ── load / clear ─────────────────────────────────────────────────────────
    def load_item(self, item: PtbItem):
        self.item = item
        # tờ A4 không khung: chỉ cần kích thước (item.canvas_size), không cấp phát ảnh nền
        self._frame_img = cached_frame(item.frame_path) if item.frame_path else None
        self._slot_imgs = self._load_imgs(original=False)
        self._orig_imgs = self._load_imgs(original=True) if self._compare else []
        self._busy = {}
        self._sel = -1
        self._drag = None
        self._swap_src = None
        self._drop_target = None
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self._drop_focus()
        self._reset_interaction()
        self.setText("")
        self._render()

    def clear(self):
        self.item = None
        self._frame_img = None
        self._drop_target = None
        self._swap_src = None
        self._slot_imgs = []
        self._orig_imgs = []
        self._busy = {}
        self._sel = -1
        self._drop_focus()
        self._reset_interaction()
        self.setText("Chọn khung để bắt đầu")
        self.setPixmap(QPixmap())

    # ── nạp ảnh xem trước (bản làm nét nếu có / ảnh gốc khi so sánh) ─────────
    def _frame_size(self) -> tuple[int, int] | None:
        """Kích thước tờ/khung (px gốc), None khi chưa nạp."""
        if self._frame_img is not None:
            return self._frame_img.width(), self._frame_img.height()
        return getattr(self.item, "canvas_size", None) if self.item is not None else None

    def _preview_dim(self, idx: int) -> int:
        """Cạnh dài giải mã ảnh xem trước của ô idx: tờ A4 theo tỉ lệ ô / tờ (lưới nhiều ô
        nhỏ không tốn RAM như ô lớn), strip PTB giữ 1800."""
        cs = getattr(self.item, "canvas_size", None)
        if not cs or self.item.frame_path:
            return 1800
        x0, y0, x1, y1 = self.item.windows[idx].bounds()
        frac = max((x1 - x0) / max(1, cs[0]), (y1 - y0) / max(1, cs[1]))
        return max(400, min(self.A4_PREVIEW_MAX_DIM, int(self.A4_PREVIEW_SHEET_DIM * frac)))

    def _slot_img(self, s: Slot, original: bool, max_dim: int):
        src = s.path if original else s.source_path()
        return fu.load_image_preview(src, max_dim) if src else None

    def _load_imgs(self, original: bool) -> list:
        return [self._slot_img(s, original, self._preview_dim(i))
                for i, s in enumerate(self.item.slots)]

    def reload_slot_image(self, idx: int, render: bool = True):
        s = self.item.slots[idx]
        self._slot_imgs[idx] = self._slot_img(s, False, self._preview_dim(idx))
        if self._compare and idx < len(self._orig_imgs):
            self._orig_imgs[idx] = self._slot_img(s, True, self._preview_dim(idx))
        if idx == self._focus:
            self._load_focus_img()
        if render:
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
        return self._frame_size()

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
        if self.item is None or self._frame_size() is None:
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
        fw, fh = self._frame_size()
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
        if self._drop_target is not None:          # đang kéo ảnh vào ô phóng to
            p.fillRect(QRectF(ox + x0 * scale, oy + y0 * scale, sw * scale, sh * scale),
                       QColor(0, 120, 212, 80))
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
        paint_slot_outlines(p, self.item.windows, self.item.slots, scale,
                            sel=self._sel, drop=self._drop_target)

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
        s.zoom, s.dx, s.dy = fu.clamp_transform(
            img.width(), img.height(), x1 - x0, y1 - y0, s.zoom, s.dx, s.dy, s.rotation,
            ZOOM_MIN, ZOOM_MAX)

    def swap_slot_images(self, a: int, b: int):
        """Sau khi item.swap_slots(a, b): đổi ảnh xem trước + lớp phủ làm nét theo."""
        for lst in (self._slot_imgs, self._orig_imgs):
            if a < len(lst) and b < len(lst):
                lst[a], lst[b] = lst[b], lst[a]
        pa, pb = self._busy.pop(a, None), self._busy.pop(b, None)
        if pa is not None:
            self._busy[b] = pa
        if pb is not None:
            self._busy[a] = pb
        for i in (a, b):
            self.clamp_slot(i)
        self._render()

    # ── kéo thả ảnh vào ô ────────────────────────────────────────────────────
    def _can_drop(self) -> bool:
        return (self.accept_photo_drops and self.item is not None
                and not self._region_mode and self._frame_size() is not None)

    def _drop_slot_at(self, pos) -> int | None:
        """Ô đích khi thả tại pos: ô phóng to (nếu đang phóng to), ô dưới con trỏ, hoặc -1
        (thả ra lề/khe → điền các ô trống). None = không nhận (không còn ô trống)."""
        if self._focus >= 0:
            return self._focus
        fx, fy = self._widget_to_frame(pos)
        idx = self._slot_at(fx, fy)
        if idx >= 0:
            return idx
        return -1 if any(s.path is None for s in self.item.slots) else None

    def _set_drop_target(self, tgt: int | None):
        if tgt != self._drop_target:
            self._drop_target = tgt
            self._render()          # chỉ vẽ lại khi ô đích đổi (dragMove bắn liên tục)

    def dragEnterEvent(self, event):
        if self._can_drop() and mime_has_local_files(event.mimeData()):
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
            self._set_drop_target(self._drop_slot_at(event.position().toPoint()))
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if not (self._can_drop() and mime_has_local_files(event.mimeData())):
            event.ignore()
            return
        tgt = self._drop_slot_at(event.position().toPoint())
        self._set_drop_target(tgt)
        if tgt is None:
            event.ignore()
        else:
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()

    def dragLeaveEvent(self, event):
        self._set_drop_target(None)

    def dropEvent(self, event):
        tgt = self._drop_slot_at(event.position().toPoint()) if self._can_drop() else None
        self._set_drop_target(None)
        if tgt is None:
            event.ignore()
            return
        paths, rej = paths_from_mime(event.mimeData())
        if not paths and not rej:
            event.ignore()
            return
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()
        if self._compare:               # ảnh mới chưa có bản làm nét → thoát so sánh
            self.set_compare(False)
        # xử lý sau khi nguồn kéo (Explorer) nhận kết quả thả
        QTimer.singleShot(0, lambda: self.photosDropped.emit(tgt, paths, rej))

    def _cancel_swap(self):
        self._swap_src = None
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self._set_drop_target(None)

    # ── events (viewport nav from ViewportZoomMixin, then region/photo) ───────
    def mousePressEvent(self, event):
        if self._swap_src is not None:
            # còn trạng thái đổi chỗ (mất sự kiện nhả chuột, hoặc bấm nút thứ 2) → hủy
            self._cancel_swap()
            return
        if self._view_mouse_press(event):
            return
        if self.item is None:
            return
        if self._region_mode:
            self._region_mouse_press(event)
            return
        fx, fy = self._widget_to_frame(event.pos())
        idx = self._slot_at(fx, fy)
        if (event.button() == Qt.MouseButton.LeftButton
                and event.modifiers() & Qt.KeyboardModifier.AltModifier
                and self._focus < 0 and not self._compare
                and idx >= 0 and self.item.slots[idx].path):
            # Alt + kéo: đổi chỗ ảnh ô này với ô thả vào
            self._swap_src = idx
            if idx != self._sel:
                self._sel = idx
                self.slotSelected.emit(idx)
            self.setCursor(Qt.CursorShape.DragMoveCursor)
            self._set_drop_target(idx)
            return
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
            self._drag_moved = False
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self._view_mouse_move(event):
            return
        if self._region_mode:
            self._region_mouse_move(event)
            return
        if self._swap_src is not None:
            if not (event.buttons() & Qt.MouseButton.LeftButton):
                self._cancel_swap()                 # đã nhả chuột ở nơi khác
                return
            fx, fy = self._widget_to_frame(event.pos())
            tgt = self._slot_at(fx, fy)
            self._set_drop_target(tgt if tgt >= 0 else None)
            return
        if self._drag is not None and self._sel >= 0:
            delta = event.pos() - self._drag
            s = self.item.slots[self._sel]
            s.dx = self._drag_dx0 + delta.x() / self._scale
            s.dy = self._drag_dy0 + delta.y() / self._scale
            self._drag_moved = True
            self.clamp_slot(self._sel)
            self._render()

    def mouseReleaseEvent(self, event):
        if self._view_mouse_release(event):
            return
        if self._region_mode:
            self._region_mouse_release(event)
            return
        if self._swap_src is not None:
            if event.button() != Qt.MouseButton.LeftButton:
                return
            src, tgt = self._swap_src, self._drop_target
            self._cancel_swap()
            if tgt is not None and tgt >= 0 and tgt != src:
                self.slotSwapRequested.emit(src, tgt)
            return
        if self._drag is not None and self._drag_moved and self._sel >= 0:
            self.slotEdited.emit(self._sel)
        self._drag = None
        self._drag_moved = False
        self.setCursor(Qt.CursorShape.ArrowCursor)

    def mouseDoubleClickEvent(self, event):
        if self._region_mode:
            self._region_double_click(event)
            return
        if self.item is None or event.button() != Qt.MouseButton.LeftButton:
            return
        idx = self._slot_at(*self._widget_to_frame(event.pos()))
        if idx >= 0 and (self._focus < 0 or idx == self._focus):
            self.slotActivated.emit(idx)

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
            self.slotEdited.emit(self._sel)
            event.accept()

    def keyPressEvent(self, event):
        if self._region_mode and self.item is not None and self._region_key(event):
            return
        if self._swap_src is not None and event.key() == Qt.Key.Key_Escape:
            self._cancel_swap()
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
