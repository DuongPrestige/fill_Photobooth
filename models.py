import os
import re
import json
import math

from PyQt6.QtGui import QImage, QPixmap, QIcon
from PyQt6.QtCore import Qt

import frame_utils as fu
import shapes as sh
from constants import (
    BASE, A4_W_MM, A4_H_MM, A4_PHOTO_DPI, A4_PHOTO_W_MM, A4_PHOTO_H_MM,
    A4_PHOTO_GAP_X_MM, A4_PHOTO_GAP_Y_MM, A4_PHOTO_MARGIN_X_MM,
    A4_PHOTO_MARGIN_Y_MM, A4_PHOTO_COLS, A4_PHOTO_ROWS, A4_PHOTO_SLOTS,
)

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

# A4 slots are about 692x1046 px at 300 DPI. Decoding huge source cards to a
# bounded size keeps RAM stable while preserving enough detail for print.
_A4_PHOTO_DECODE_SCALE = 2.0
_A4_PHOTO_DECODE_MAX_DIM = 3000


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
    __slots__ = ("path", "zoom", "dx", "dy", "rotation", "brightness",
                 "saturation", "enhanced_path", "enhance_level", "use_enhanced")

    def __init__(self):
        self.path: str | None = None
        self.zoom: float = 1.0
        self.dx: float = 0.0
        self.dy: float = 0.0
        self.rotation: float = 0.0
        self.brightness: float = 0.0   # -100..100, 0 = giữ nguyên
        self.saturation: float = 0.0   # -100 (đen trắng)..100, 0 = giữ nguyên
        self.enhanced_path: str | None = None   # bản làm nét AI (file cache), nếu có
        self.enhance_level: str | None = None   # "light" / "strong"
        self.use_enhanced: bool = True          # tắt để quay về ảnh gốc, giữ cache

    def set_photo(self, path: str | None):
        """Đổi ảnh của ô — bỏ bản làm nét của ảnh cũ (KHÔNG gán .path trực tiếp)."""
        self.path = path
        self.enhanced_path = None
        self.enhance_level = None
        self.use_enhanced = True

    def is_enhanced(self) -> bool:
        return bool(self.path and self.enhanced_path and self.use_enhanced
                    and os.path.isfile(self.enhanced_path))

    def source_path(self) -> str | None:
        """Ảnh dùng để vẽ/xuất: bản làm nét nếu đang bật, ngược lại ảnh gốc."""
        return self.enhanced_path if self.is_enhanced() else self.path

    def reset_transform(self):
        self.zoom = 1.0
        self.dx = 0.0
        self.dy = 0.0
        self.rotation = 0.0
        self.brightness = 0.0
        self.saturation = 0.0

    def copy_from(self, other: "Slot"):
        """Copy photo + all adjustments from another slot (dùng khi đổi khung)."""
        self.path = other.path
        self.zoom, self.dx, self.dy = other.zoom, other.dx, other.dy
        self.rotation = other.rotation
        self.brightness = other.brightness
        self.saturation = other.saturation
        self.enhanced_path = other.enhanced_path
        self.enhance_level = other.enhance_level
        self.use_enhanced = other.use_enhanced

    def render_dict(self, image: QImage | None) -> dict | None:
        """Slot dict consumed by frame_utils compose_* (None when no image)."""
        if image is None:
            return None
        return {
            "image": image,
            "zoom": self.zoom,
            "dx": self.dx,
            "dy": self.dy,
            "rotation": self.rotation,
            "brightness": self.brightness,
            "saturation": self.saturation,
        }


def _mm_to_px(v: float, dpi: int = A4_PHOTO_DPI) -> int:
    return int(round(v / 25.4 * dpi))


def a4_photo_canvas_size() -> tuple[int, int]:
    return _mm_to_px(A4_W_MM), _mm_to_px(A4_H_MM)


def a4_photo_windows() -> list:
    x0 = _mm_to_px(A4_PHOTO_MARGIN_X_MM)
    y0 = _mm_to_px(A4_PHOTO_MARGIN_Y_MM)
    w = _mm_to_px(A4_PHOTO_W_MM)
    h = _mm_to_px(A4_PHOTO_H_MM)
    gap_x = _mm_to_px(A4_PHOTO_GAP_X_MM)
    gap_y = _mm_to_px(A4_PHOTO_GAP_Y_MM)
    wins = []
    for r in range(A4_PHOTO_ROWS):
        for c in range(A4_PHOTO_COLS):
            x = x0 + c * (w + gap_x)
            y = y0 + r * (h + gap_y)
            wins.append(sh.RectShape(x, y, x + w, y + h))
    return wins


class PtbItem:
    def __init__(self, frame_path: str | None, windows: list, n_slots: int,
                 canvas_size: tuple[int, int] | None = None):
        self.frame_path = frame_path
        self.windows = windows
        self.slots = [Slot() for _ in range(n_slots)]
        self.canvas_size = canvas_size

    def filled(self) -> int:
        return sum(1 for s in self.slots if s.path)

    def is_partial(self) -> bool:
        return self.filled() < len(self.slots)


def _slot_decode_max_dim(item: PtbItem, idx: int, render_scale: float = 1.0) -> int:
    x0, y0, x1, y1 = item.windows[idx].bounds()
    slot = item.slots[idx]
    max_side = max(x1 - x0, y1 - y0) * max(0.01, render_scale)
    max_side *= max(1.0, slot.zoom) * _A4_PHOTO_DECODE_SCALE
    return max(256, min(_A4_PHOTO_DECODE_MAX_DIM, int(math.ceil(max_side))))


def _slot_dicts(item: PtbItem, bounded: bool = False,
                render_scale: float = 1.0) -> list:
    slot_dicts = []
    for i, s in enumerate(item.slots):
        src = s.source_path()
        if src:
            if bounded:
                img = fu.load_image_bounded(
                    src, _slot_decode_max_dim(item, i, render_scale)
                )
            else:
                img = fu.load_image(src)
            slot_dicts.append(s.render_dict(img))
        else:
            slot_dicts.append(None)
    return slot_dicts


def render_item(item: PtbItem, fmt: str = "PNG") -> QImage | None:
    """Load frame + photos fresh, compose, return full-res QImage."""
    if item.frame_path:
        slot_dicts = _slot_dicts(item)
        frame = cached_frame(item.frame_path)
        if frame is None:
            return None
        return fu.compose_strip(frame, item.windows, slot_dicts, fmt)
    if item.canvas_size:
        slot_dicts = _slot_dicts(item, bounded=True)
        return fu.compose_canvas(item.canvas_size, item.windows, slot_dicts, fmt)
    return None


def new_a4_photo_item() -> PtbItem:
    return PtbItem(None, a4_photo_windows(), A4_PHOTO_SLOTS, a4_photo_canvas_size())


def render_item_scaled(item: PtbItem, target_size: tuple[int, int],
                       fmt: str = "PNG") -> QImage | None:
    """Render a preview-sized item without creating a full-resolution canvas first."""
    if item.canvas_size and not item.frame_path:
        src_w, src_h = item.canvas_size
        render_scale = min(target_size[0] / src_w, target_size[1] / src_h)
        slot_dicts = _slot_dicts(item, bounded=True, render_scale=render_scale)
        return fu.compose_canvas_scaled(
            item.canvas_size, target_size, item.windows, slot_dicts, fmt
        )
    img = render_item(item, fmt)
    if img is None:
        return None
    return img.scaled(
        target_size[0], target_size[1],
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
