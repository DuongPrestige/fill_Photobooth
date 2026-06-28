"""
shapes.py — Pure-logic fill-region shapes (no local imports).

A fill region ("window") on a photobooth frame can be a rectangle, ellipse,
star, or free polygon. Every shape exposes the same interface so the rest of
the app can treat them uniformly:

    bounds()      -> (x0, y0, x1, y1)   bounding box, for cover-fit / zoom / pan
    contains(x,y) -> bool               hit-test in frame-pixel coords
    clip_path()   -> QPainterPath       absolute frame-pixel mask, for compositing
    to_dict()     -> dict               serialization
    Shape.from_dict(d) -> Shape         deserialization (dispatch on d["type"])

Editor helpers (pure math, used by the region editor canvas):
    translate(dx, dy)
    handles()         -> list[(x, y)]
    move_handle(i, x, y)
    from_bbox(x0, y0, x1, y1) -> Shape  (classmethod)

This module imports only PyQt6.QtCore/QtGui + stdlib math. It must NOT import
any local project module (constants, frame_utils, models, ui).
"""
import math

from PyQt6.QtCore import QRectF, QPointF
from PyQt6.QtGui import QPainterPath, QPolygonF


def _norm(x0, y0, x1, y1):
    """Return the bbox with x0<x1, y0<y1."""
    if x1 < x0:
        x0, x1 = x1, x0
    if y1 < y0:
        y0, y1 = y1, y0
    return float(x0), float(y0), float(x1), float(y1)


# ──────────────────────────────────────────────
# Base
# ──────────────────────────────────────────────
class Shape:
    type = "base"

    # ── geometry (override) ──────────────────────
    def bounds(self) -> tuple[float, float, float, float]:
        raise NotImplementedError

    def contains(self, x: float, y: float) -> bool:
        return self.clip_path().contains(QPointF(x, y))

    def clip_path(self) -> QPainterPath:
        raise NotImplementedError

    def area(self) -> float:
        x0, y0, x1, y1 = self.bounds()
        return (x1 - x0) * (y1 - y0)

    # ── serialization (override) ─────────────────
    def to_dict(self) -> dict:
        raise NotImplementedError

    @staticmethod
    def from_dict(d: dict) -> "Shape":
        t = d.get("type", "rect")
        if t == "rect":
            return RectShape(d["x0"], d["y0"], d["x1"], d["y1"])
        if t == "ellipse":
            return EllipseShape(d["x0"], d["y0"], d["x1"], d["y1"])
        if t == "star":
            return StarShape(d["cx"], d["cy"], d["ro"], d["ri"],
                             d.get("n", 5), d.get("rot", 0.0))
        if t == "polygon":
            return PolygonShape([(p[0], p[1]) for p in d["pts"]])
        raise ValueError(f"Unknown shape type: {t!r}")

    # ── editor helpers (override) ────────────────
    def translate(self, dx: float, dy: float):
        raise NotImplementedError

    def handles(self) -> list[tuple[float, float]]:
        raise NotImplementedError

    def move_handle(self, i: int, x: float, y: float):
        raise NotImplementedError

    @classmethod
    def from_bbox(cls, x0, y0, x1, y1) -> "Shape":
        raise NotImplementedError


# ──────────────────────────────────────────────
# Rectangle (backward-compatible default)
# ──────────────────────────────────────────────
class RectShape(Shape):
    type = "rect"

    def __init__(self, x0, y0, x1, y1):
        self.x0, self.y0, self.x1, self.y1 = _norm(x0, y0, x1, y1)

    def bounds(self):
        return self.x0, self.y0, self.x1, self.y1

    def contains(self, x, y):
        return self.x0 <= x <= self.x1 and self.y0 <= y <= self.y1

    def clip_path(self):
        p = QPainterPath()
        p.addRect(QRectF(self.x0, self.y0, self.x1 - self.x0, self.y1 - self.y0))
        return p

    def to_dict(self):
        return {"type": "rect", "x0": self.x0, "y0": self.y0,
                "x1": self.x1, "y1": self.y1}

    def translate(self, dx, dy):
        self.x0 += dx; self.y0 += dy; self.x1 += dx; self.y1 += dy

    def handles(self):
        # 4 corners: TL, TR, BR, BL
        return [(self.x0, self.y0), (self.x1, self.y0),
                (self.x1, self.y1), (self.x0, self.y1)]

    def move_handle(self, i, x, y):
        if i == 0:
            self.x0, self.y0 = x, y
        elif i == 1:
            self.x1, self.y0 = x, y
        elif i == 2:
            self.x1, self.y1 = x, y
        elif i == 3:
            self.x0, self.y1 = x, y
        self.x0, self.y0, self.x1, self.y1 = _norm(self.x0, self.y0, self.x1, self.y1)

    @classmethod
    def from_bbox(cls, x0, y0, x1, y1):
        return cls(x0, y0, x1, y1)


# ──────────────────────────────────────────────
# Ellipse / circle (stored as bbox)
# ──────────────────────────────────────────────
class EllipseShape(Shape):
    type = "ellipse"

    def __init__(self, x0, y0, x1, y1):
        self.x0, self.y0, self.x1, self.y1 = _norm(x0, y0, x1, y1)

    def bounds(self):
        return self.x0, self.y0, self.x1, self.y1

    def contains(self, x, y):
        rx = (self.x1 - self.x0) / 2.0
        ry = (self.y1 - self.y0) / 2.0
        if rx <= 0 or ry <= 0:
            return False
        cx = (self.x0 + self.x1) / 2.0
        cy = (self.y0 + self.y1) / 2.0
        nx = (x - cx) / rx
        ny = (y - cy) / ry
        return nx * nx + ny * ny <= 1.0

    def clip_path(self):
        p = QPainterPath()
        p.addEllipse(QRectF(self.x0, self.y0,
                            self.x1 - self.x0, self.y1 - self.y0))
        return p

    def to_dict(self):
        return {"type": "ellipse", "x0": self.x0, "y0": self.y0,
                "x1": self.x1, "y1": self.y1}

    def translate(self, dx, dy):
        self.x0 += dx; self.y0 += dy; self.x1 += dx; self.y1 += dy

    def handles(self):
        return [(self.x0, self.y0), (self.x1, self.y0),
                (self.x1, self.y1), (self.x0, self.y1)]

    def move_handle(self, i, x, y):
        if i == 0:
            self.x0, self.y0 = x, y
        elif i == 1:
            self.x1, self.y0 = x, y
        elif i == 2:
            self.x1, self.y1 = x, y
        elif i == 3:
            self.x0, self.y1 = x, y
        self.x0, self.y0, self.x1, self.y1 = _norm(self.x0, self.y0, self.x1, self.y1)

    @classmethod
    def from_bbox(cls, x0, y0, x1, y1):
        return cls(x0, y0, x1, y1)


# ──────────────────────────────────────────────
# Star (cx, cy, outer radius, inner radius, points, rotation)
# ──────────────────────────────────────────────
class StarShape(Shape):
    type = "star"

    def __init__(self, cx, cy, ro, ri, n=5, rot=0.0):
        self.cx = float(cx)
        self.cy = float(cy)
        self.ro = float(ro)
        self.ri = float(ri)
        self.n = int(n)
        self.rot = float(rot)

    def _vertices(self) -> list[tuple[float, float]]:
        pts = []
        # start at top (-90°) so the star points up by default
        step = math.pi / self.n
        for k in range(2 * self.n):
            r = self.ro if k % 2 == 0 else self.ri
            ang = -math.pi / 2 + self.rot + k * step
            pts.append((self.cx + r * math.cos(ang),
                        self.cy + r * math.sin(ang)))
        return pts

    def bounds(self):
        pts = self._vertices()
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return min(xs), min(ys), max(xs), max(ys)

    def clip_path(self):
        p = QPainterPath()
        p.addPolygon(QPolygonF([QPointF(x, y) for x, y in self._vertices()]))
        p.closeSubpath()
        return p

    def to_dict(self):
        return {"type": "star", "cx": self.cx, "cy": self.cy,
                "ro": self.ro, "ri": self.ri, "n": self.n, "rot": self.rot}

    def translate(self, dx, dy):
        self.cx += dx; self.cy += dy

    def handles(self):
        # handle 0 = center (move), handle 1 = top outer point (resize radius)
        x0, y0, x1, y1 = self.bounds()
        top = (self.cx + self.ro * math.cos(-math.pi / 2 + self.rot),
               self.cy + self.ro * math.sin(-math.pi / 2 + self.rot))
        return [(self.cx, self.cy), top]

    def move_handle(self, i, x, y):
        if i == 0:
            self.cx, self.cy = x, y
        elif i == 1:
            # dragging the outer point resizes ro (and ri proportionally)
            new_ro = math.hypot(x - self.cx, y - self.cy)
            if new_ro > 1:
                ratio = self.ri / self.ro if self.ro > 0 else 0.4
                self.ro = new_ro
                self.ri = new_ro * ratio

    @classmethod
    def from_bbox(cls, x0, y0, x1, y1):
        x0, y0, x1, y1 = _norm(x0, y0, x1, y1)
        cx = (x0 + x1) / 2.0
        cy = (y0 + y1) / 2.0
        ro = min(x1 - x0, y1 - y0) / 2.0
        return cls(cx, cy, ro, ro * 0.4, n=5, rot=0.0)


# ──────────────────────────────────────────────
# Free polygon
# ──────────────────────────────────────────────
class PolygonShape(Shape):
    type = "polygon"

    def __init__(self, pts: list[tuple[float, float]]):
        self.pts = [(float(x), float(y)) for x, y in pts]

    def bounds(self):
        if not self.pts:
            return 0.0, 0.0, 0.0, 0.0
        xs = [p[0] for p in self.pts]
        ys = [p[1] for p in self.pts]
        return min(xs), min(ys), max(xs), max(ys)

    def clip_path(self):
        p = QPainterPath()
        if self.pts:
            p.addPolygon(QPolygonF([QPointF(x, y) for x, y in self.pts]))
            p.closeSubpath()
        return p

    def area(self):
        # shoelace; falls back to bbox area if degenerate
        n = len(self.pts)
        if n < 3:
            return 0.0
        s = 0.0
        for i in range(n):
            x0, y0 = self.pts[i]
            x1, y1 = self.pts[(i + 1) % n]
            s += x0 * y1 - x1 * y0
        return abs(s) / 2.0

    def to_dict(self):
        return {"type": "polygon", "pts": [[x, y] for x, y in self.pts]}

    def translate(self, dx, dy):
        self.pts = [(x + dx, y + dy) for x, y in self.pts]

    def handles(self):
        return list(self.pts)

    def move_handle(self, i, x, y):
        if 0 <= i < len(self.pts):
            self.pts[i] = (x, y)

    @classmethod
    def from_bbox(cls, x0, y0, x1, y1):
        # default polygon = the bbox rectangle (4 points)
        x0, y0, x1, y1 = _norm(x0, y0, x1, y1)
        return cls([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])


# ──────────────────────────────────────────────
# Backward-compatible coercion
# ──────────────────────────────────────────────
def shape_from_any(obj) -> Shape:
    """
    Coerce either a legacy rect tuple/list [x0,y0,x1,y1] or a shape dict
    into a Shape instance.
    """
    if isinstance(obj, Shape):
        return obj
    if isinstance(obj, dict):
        return Shape.from_dict(obj)
    if isinstance(obj, (list, tuple)) and len(obj) == 4 \
            and not isinstance(obj[0], (list, tuple, dict)):
        return RectShape(*obj)
    raise ValueError(f"Cannot build a Shape from: {obj!r}")
