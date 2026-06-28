import os
import re
import json

from PyQt6.QtGui import QImage, QPixmap, QIcon
from PyQt6.QtCore import Qt

import frame_utils as fu
import shapes as sh
from constants import BASE

# ── Frame image cache (in-memory, keyed by path) ─────────────────────────────
_frame_cache: dict[str, QImage] = {}

# ── Frame metadata store (display names + manual fill regions) ────────────────
# Kept in a SEPARATE file from frames_cache.json so that deleting the auto-detect
# cache (the documented "force re-detect" action) never wipes manual edits.
# Schema, keyed by frame basename:
#   { "<file>.png": { "display_name": str, "regions": [ <shape dict>, ... ] } }
# "regions" present  -> authoritative manual override of auto-detection.
# "regions" absent   -> fall back to frame_utils.detect_windows.
_META_FILE = os.path.join(BASE, "frames_meta.json")
_meta: dict = {}
_meta_loaded = False


def load_meta():
    global _meta, _meta_loaded
    if _meta_loaded:
        return
    _meta_loaded = True
    try:
        with open(_META_FILE, "r", encoding="utf-8") as f:
            _meta = json.load(f)
    except Exception:
        _meta = {}


def _save_meta():
    try:
        with open(_META_FILE, "w", encoding="utf-8") as f:
            json.dump(_meta, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def frame_display_name(path: str) -> str:
    """User-set display name, or the filename without extension."""
    load_meta()
    key = os.path.basename(path)
    name = _meta.get(key, {}).get("display_name")
    return name if name else os.path.splitext(key)[0]


def set_display_name(path: str, name: str):
    load_meta()
    key = os.path.basename(path)
    _meta.setdefault(key, {})["display_name"] = name.strip()
    _save_meta()


def get_manual_regions(path: str) -> list | None:
    """Return manual regions as list[Shape], or None if none saved."""
    load_meta()
    key = os.path.basename(path)
    regions = _meta.get(key, {}).get("regions")
    if regions is None:
        return None
    return [sh.shape_from_any(r) for r in regions]


def set_manual_regions(path: str, shape_list: list):
    """Persist manual fill regions (list[Shape]) as the override for this frame."""
    load_meta()
    key = os.path.basename(path)
    _meta.setdefault(key, {})["regions"] = [s.to_dict() for s in shape_list]
    _save_meta()


def clear_manual_regions(path: str):
    """Drop the manual override so the frame falls back to auto-detection."""
    load_meta()
    key = os.path.basename(path)
    if key in _meta and "regions" in _meta[key]:
        del _meta[key]["regions"]
        if not _meta[key]:
            del _meta[key]
        _save_meta()


def delete_frame_meta(path: str):
    """Forget all metadata for a frame (used when the frame is deleted)."""
    load_meta()
    key = os.path.basename(path)
    if key in _meta:
        del _meta[key]
        _save_meta()


def resolve_regions(path: str) -> list:
    """
    Fill regions for a frame as list[Shape]: manual override if present,
    otherwise the auto-detected rectangles (wrapped as RectShape).
    """
    manual = get_manual_regions(path)
    if manual is not None:
        return manual
    return [sh.shape_from_any(w) for w in fu.detect_windows(path)]


# ── Frame layout classification ───────────────────────────────────────────────
LAYOUTS: list[str] = ["1×3", "1×4", "2×2", "2×3"]

# Filenames like "1x4 (3).png" / "2X2_blue.png" carry the layout in their name.
# Accept ASCII 'x' or '×' as the separator, anywhere in the name, case-insensitive.
_NAME_LAYOUT_RE = re.compile(r"(\d)\s*[x×]\s*(\d)", re.IGNORECASE)


def layout_from_name(path: str) -> str | None:
    """Infer a layout tag from the filename, e.g. '1x4 (3).png' → '1×4'.
    Returns a value in LAYOUTS or None."""
    mobj = _NAME_LAYOUT_RE.search(os.path.basename(path))
    if not mobj:
        return None
    tag = f"{mobj.group(1)}×{mobj.group(2)}"
    return tag if tag in LAYOUTS else None


def get_layout(path: str) -> str | None:
    """Layout tag for a frame: explicit manual tag if set, otherwise inferred
    from the filename (e.g. '1x4 (3).png' → '1×4'). None if neither applies."""
    load_meta()
    tag = _meta.get(os.path.basename(path), {}).get("layout")
    if tag:
        return tag
    return layout_from_name(path)


def guess_layout(regions: list) -> str | None:
    """Guess layout from region geometry. Returns '1×3','1×4','2×2','2×3', or None."""
    n = len(regions)
    if n == 3:
        return "1×3"
    if n == 6:
        return "2×3"
    if n == 4:
        # Distinguish 1×4 (single column) from 2×2 (two columns).
        # Compute x-center of each region; if they spread > 25% of the frame
        # width, the windows are in two distinct columns → 2×2.
        bounds = [r.bounds() for r in regions]
        x_centers = [(b[0] + b[2]) / 2.0 for b in bounds]
        frame_w = max(b[2] for b in bounds)
        spread = max(x_centers) - min(x_centers)
        return "2×2" if spread > frame_w * 0.25 else "1×4"
    return None


def set_layout(path: str, layout: str | None):
    """Assign or clear a layout tag for a frame."""
    load_meta()
    key = os.path.basename(path)
    _meta.setdefault(key, {})
    if layout:
        _meta[key]["layout"] = layout
    else:
        _meta[key].pop("layout", None)
        if not _meta[key]:
            del _meta[key]
    _save_meta()


def delete_frame(path: str):
    """Delete a frame PNG from disk and forget all its state.

    Removes the file, its metadata (display name + manual regions), its
    auto-detect cache entry, and the in-memory image cache entry. Raises
    OSError if the file cannot be removed.
    """
    os.remove(path)
    delete_frame_meta(path)
    fu.forget_cache(path)
    _frame_cache.pop(path, None)

# ── Last photo directory preference ──────────────────────────────────────────
_last_photo_dir = os.path.expanduser("~")


def last_photo_dir() -> str:
    return _last_photo_dir if os.path.isdir(_last_photo_dir) else os.path.expanduser("~")


def remember_photo_dir(path: str):
    global _last_photo_dir
    d = path if os.path.isdir(path) else os.path.dirname(path)
    if d and os.path.isdir(d):
        _last_photo_dir = d


def cached_frame(path: str) -> QImage | None:
    img = _frame_cache.get(path)
    if img is None:
        img = fu.load_image(path)
        if img is not None:
            _frame_cache[path] = img
    return img


# ── Data model ────────────────────────────────────────────────────────────────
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
    """Load frame + photos fresh, compose, return full-res QImage."""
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
