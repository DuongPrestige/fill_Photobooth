"""
viewport_zoom.py — Reusable canvas viewport zoom/pan (mixin).

Both StripCanvas and RegionEditorCanvas let the user zoom/pan the WHOLE canvas
view (distinct from per-photo zoom): Ctrl+Scroll zooms toward the cursor,
Space+drag or middle-drag pans, Ctrl+Space fits. The logic is identical, so it
lives here once.

The mixin owns the view state and exposes:
  - reset_view(), _clamp_view_pan(), _widget_to_frame()  (used by host._render)
  - _view_mouse_press/move/release(ev), _view_wheel(ev),
    _view_key_press/release(ev) — each returns True if it consumed the event.

The host routes its Qt events into these helpers FIRST, then falls back to its
own behavior (region editing, photo drag) when they return False. This keeps the
host-specific event ordering in the host while removing the duplicated nav code.

Host requirements (already present on both canvases):
    self._render()                  redraw
    self._ox, self._oy, self._scale display mapping (set in host._render)
    self.width()/height(), setCursor()   (QWidget)
Host must call self._init_viewport() in __init__ and use self._clamp_view_pan()
inside its _render().
"""
from PyQt6.QtCore import Qt

_VIEW_ZOOM_MIN = 0.5
_VIEW_ZOOM_MAX = 6.0
_VIEW_ZOOM_STEP = 1.15


class ViewportZoomMixin:
    def _init_viewport(self):
        self._view_zoom = 1.0
        self._view_pan_x = 0.0
        self._view_pan_y = 0.0
        self._view_drag = None
        self._view_drag_pan0 = (0.0, 0.0)
        self._space_held = False

    # ── helpers used by host._render ─────────────────────────────────────────
    def reset_view(self):
        """Fit content to the widget (Ctrl+Space)."""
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

    def _widget_to_frame(self, pos) -> tuple[float, float]:
        return ((pos.x() - self._ox) / self._scale,
                (pos.y() - self._oy) / self._scale)

    # ── event helpers (return True if consumed) ──────────────────────────────
    def _is_pan_trigger(self, event) -> bool:
        return event.button() == Qt.MouseButton.MiddleButton or (
            event.button() == Qt.MouseButton.LeftButton and self._space_held)

    def _view_mouse_press(self, event) -> bool:
        if self._is_pan_trigger(event):
            self._view_drag = event.pos()
            self._view_drag_pan0 = (self._view_pan_x, self._view_pan_y)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return True
        return False

    def _view_mouse_move(self, event) -> bool:
        if self._view_drag is not None:
            delta = event.pos() - self._view_drag
            self._view_pan_x = self._view_drag_pan0[0] + delta.x()
            self._view_pan_y = self._view_drag_pan0[1] + delta.y()
            self._render()
            return True
        return False

    def _view_mouse_release(self, event) -> bool:
        if self._view_drag is not None and self._is_pan_trigger(event):
            self._view_drag = None
            self.setCursor(Qt.CursorShape.OpenHandCursor if self._space_held
                           else Qt.CursorShape.ArrowCursor)
            event.accept()
            return True
        return False

    def _view_wheel(self, event) -> bool:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            factor = _VIEW_ZOOM_STEP if event.angleDelta().y() > 0 else 1.0 / _VIEW_ZOOM_STEP
            pos = event.position()
            cx = pos.x() - self.width() / 2.0
            cy = pos.y() - self.height() / 2.0
            self._view_pan_x = cx + factor * (self._view_pan_x - cx)
            self._view_pan_y = cy + factor * (self._view_pan_y - cy)
            self._view_zoom = max(_VIEW_ZOOM_MIN,
                                  min(_VIEW_ZOOM_MAX, self._view_zoom * factor))
            self._render()
            event.accept()
            return True
        return False

    def _view_key_press(self, event) -> bool:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                self.reset_view()
            else:
                self._space_held = True
                self.setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return True
        return False

    def _view_key_release(self, event) -> bool:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_held = False
            self._view_drag = None          # cancel any in-progress space-pan
            self.setCursor(Qt.CursorShape.ArrowCursor)
            event.accept()
            return True
        return False
