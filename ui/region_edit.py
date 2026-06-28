"""
region_edit.py — Reusable fill-region editing controller (mixin).

The same add/move/resize/delete interaction is needed in two places:
  - FrameManager's RegionEditorCanvas (edit a frame's regions, save on demand)
  - StripCanvas (edit regions while composing, auto-save, keep slots in sync)

RegionEditMixin holds the whole state machine (idle/creating/creating_poly/
moving/resizing), hit-testing and overlay drawing. It never touches `models`
or a concrete region list directly — the host wires it up through hooks, so
each host controls persistence and any side effects (e.g. StripCanvas keeping
`windows` parallel with `slots`).

Host requirements:
  attributes/methods already present on both canvases:
    self._frame_img            QImage | None
    self._scale                float (display scale, set in the host's _render)
    self._widget_to_frame(pos) -> (fx, fy)
    self._render()             redraw
  hooks the host must implement:
    _regions() -> list[Shape]
    _region_frame_size() -> (w, h)
    _region_selected() -> int
    _set_region_selected(idx)        (host stores + may emit a signal)
    _on_region_added(shape)          (append to host list; host side effects)
    _on_region_removed(idx)          (remove from host list; host side effects)
    _on_region_mutated()             (commit point: persist + redraw)

The host calls self._init_region_edit() in its __init__, routes Qt events to
_region_mouse_press/move/release, _region_double_click, _region_key, and draws
the overlay via _paint_regions(painter, scale).
"""
from PyQt6.QtCore import Qt, QRectF, QPointF
from PyQt6.QtGui import QColor, QPen, QTransform

import shapes as sh

# shape picker shared by FrameManager and StripEditor toolbars
_SHAPE_ITEMS = [
    ("Chữ nhật", "rect"),
    ("Elip / Tròn", "ellipse"),
    ("Ngôi sao", "star"),
    ("Đa giác", "polygon"),
]

_SEL = QColor("#0078d4")
_IDLE = QColor(0, 200, 255, 180)
_HANDLE = 7          # handle square half-size (display px)
_MIN_AREA = 100      # discard regions smaller than this (frame px²)


def _cls_for(shape_type: str):
    return {
        "rect": sh.RectShape,
        "ellipse": sh.EllipseShape,
        "star": sh.StarShape,
        "polygon": sh.PolygonShape,
    }[shape_type]


class RegionEditMixin:
    # ── setup ──────────────────────────────────────────────────────────────────
    def _init_region_edit(self):
        self._mode = "idle"       # idle | creating | creating_poly | moving | resizing
        self._pending_type = None
        self._active_handle = -1
        self._drag_start = (0.0, 0.0)
        self._poly_pts = []

    def _reset_interaction(self):
        self._mode = "idle"
        self._pending_type = None
        self._active_handle = -1
        self._poly_pts = []

    # ── public actions ─────────────────────────────────────────────────────────
    def start_add(self, shape_type: str):
        self._pending_type = shape_type
        self._set_region_selected(-1)
        if shape_type == "polygon":
            self._mode = "creating_poly"
            self._poly_pts = []
        else:
            self._mode = "creating"
        self._render()

    def delete_selected(self):
        idx = self._region_selected()
        if 0 <= idx < len(self._regions()):
            self._on_region_removed(idx)
            self._set_region_selected(-1)
            self._on_region_mutated()

    # ── overlay drawing (called by host._render) ────────────────────────────────
    def _paint_regions(self, p, scale):
        regions = self._regions()
        sel = self._region_selected()
        xform = QTransform().scale(scale, scale)
        for i, s in enumerate(regions):
            on = (i == sel)
            p.setPen(QPen(_SEL if on else _IDLE, 3 if on else 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(xform.map(s.clip_path()))
            x0, y0, x1, y1 = s.bounds()
            r = QRectF(x0 * scale, y0 * scale, (x1 - x0) * scale, (y1 - y0) * scale)
            p.setPen(QColor(255, 255, 255, 220))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, str(i + 1))

        if 0 <= sel < len(regions):
            p.setPen(QPen(QColor("white"), 1))
            p.setBrush(_SEL)
            for hx, hy in regions[sel].handles():
                cx, cy = hx * scale, hy * scale
                p.drawRect(QRectF(cx - _HANDLE, cy - _HANDLE, 2 * _HANDLE, 2 * _HANDLE))

        if self._mode == "creating_poly" and self._poly_pts:
            p.setPen(QPen(_SEL, 2, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            for j in range(len(self._poly_pts) - 1):
                x0, y0 = self._poly_pts[j]
                x1, y1 = self._poly_pts[j + 1]
                p.drawLine(QPointF(x0 * scale, y0 * scale),
                           QPointF(x1 * scale, y1 * scale))
            p.setBrush(_SEL)
            for x, y in self._poly_pts:
                p.drawEllipse(QPointF(x * scale, y * scale), 4, 4)

    # ── hit-testing ─────────────────────────────────────────────────────────────
    def _clamp_pt(self, x, y):
        if self._frame_img is None:
            return x, y
        w, h = self._region_frame_size()
        return max(0.0, min(w, x)), max(0.0, min(h, y))

    def _handle_at(self, fx, fy) -> int:
        idx = self._region_selected()
        regions = self._regions()
        if not (0 <= idx < len(regions)):
            return -1
        tol = (_HANDLE + 3) / self._scale
        for i, (hx, hy) in enumerate(regions[idx].handles()):
            if abs(fx - hx) <= tol and abs(fy - hy) <= tol:
                return i
        return -1

    def _shape_at(self, fx, fy) -> int:
        regions = self._regions()
        for i in reversed(range(len(regions))):
            if regions[i].contains(fx, fy):
                return i
        return -1

    # ── event handlers (host routes Qt events here) ─────────────────────────────
    def _region_mouse_press(self, event):
        if self._frame_img is None:
            return
        fx, fy = self._widget_to_frame(event.pos())
        fx, fy = self._clamp_pt(fx, fy)

        if self._mode == "creating_poly":
            tol = (_HANDLE + 3) / self._scale
            if (len(self._poly_pts) >= 3
                    and abs(fx - self._poly_pts[0][0]) <= tol
                    and abs(fy - self._poly_pts[0][1]) <= tol):
                self._finish_polygon()
                return
            self._poly_pts.append((fx, fy))
            self._render()
            return

        if self._mode == "creating" and self._pending_type:
            self._drag_start = (fx, fy)
            cls = _cls_for(self._pending_type)
            self._on_region_added(cls.from_bbox(fx, fy, fx + 1, fy + 1))
            self._set_region_selected(len(self._regions()) - 1)
            return

        h = self._handle_at(fx, fy)
        if h >= 0:
            self._mode = "resizing"
            self._active_handle = h
            return
        idx = self._shape_at(fx, fy)
        if idx != self._region_selected():
            self._set_region_selected(idx)
        if idx >= 0:
            self._mode = "moving"
            self._drag_start = (fx, fy)
        self._render()

    def _region_mouse_move(self, event):
        if self._frame_img is None:
            return
        sel = self._region_selected()
        fx, fy = self._widget_to_frame(event.pos())
        fx, fy = self._clamp_pt(fx, fy)
        regions = self._regions()

        if self._mode == "creating" and sel >= 0:
            x0, y0 = self._drag_start
            regions[sel] = _cls_for(self._pending_type).from_bbox(x0, y0, fx, fy)
            self._render()
        elif self._mode == "moving" and sel >= 0:
            ox, oy = self._drag_start
            regions[sel].translate(fx - ox, fy - oy)
            self._drag_start = (fx, fy)
            self._render()
        elif self._mode == "resizing" and sel >= 0:
            regions[sel].move_handle(self._active_handle, fx, fy)
            self._render()

    def _region_mouse_release(self, event):
        sel = self._region_selected()
        if self._mode == "creating" and sel >= 0:
            if self._regions()[sel].area() < _MIN_AREA:
                self._on_region_removed(sel)
                self._set_region_selected(-1)
            self._mode = "idle"
            self._pending_type = None
            self._on_region_mutated()
        elif self._mode in ("moving", "resizing"):
            self._mode = "idle"
            self._active_handle = -1
            self._on_region_mutated()

    def _region_double_click(self, event):
        if self._mode == "creating_poly":
            self._finish_polygon()

    def _region_key(self, event) -> bool:
        """Handle a key for region editing. Returns True if consumed."""
        k = event.key()
        if k in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.delete_selected()
            return True
        if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self._mode == "creating_poly":
                self._finish_polygon()
                return True
        elif k == Qt.Key.Key_Escape:
            if self._mode == "creating_poly":
                self._poly_pts = []
                self._mode = "idle"
                self._pending_type = None
                self._render()
                return True
        return False

    def _finish_polygon(self):
        added = False
        if len(self._poly_pts) >= 3:
            poly = sh.PolygonShape(self._poly_pts)
            if poly.area() >= _MIN_AREA:
                self._on_region_added(poly)
                self._set_region_selected(len(self._regions()) - 1)
                added = True
        self._poly_pts = []
        self._mode = "idle"
        self._pending_type = None
        if added:
            self._on_region_mutated()
        else:
            self._render()
