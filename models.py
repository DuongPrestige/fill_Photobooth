import os
import re
import math
import time

from PyQt6.QtGui import QImage
from PyQt6.QtCore import Qt

import frame_utils as fu
import shapes as sh
import sheet_layout as sl
from constants import (
    BASE, A4_PHOTO_DPI, A4_DECODE_HARD_MAX, IMAGE_EXTS, UNSUPPORTED_PHOTO_EXTS, PASTE_DIR,
    ZOOM_MIN, ZOOM_MAX,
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
_meta_error: str | None = None


def load_meta():
    """Đọc frames_meta.json 1 lần. File hỏng → sao lưu .bak + báo (take_meta_error);
    file đang bị khóa → dùng tạm rỗng, KHÔNG ghi đè (lần sau đọc lại)."""
    global _meta, _meta_loaded, _meta_error
    if _meta_loaded:
        return
    try:
        data = fu.read_json(_META_FILE, {}, backup_corrupt=True)
        _meta_loaded = True
        _meta_error = None          # lần trước bị khóa, giờ đọc được → không còn gì để báo
    except fu.JsonCorrupt as e:
        data, _meta_error, _meta_loaded = {}, str(e), True
    except fu.JsonUnreadable as e:
        data, _meta_error = {}, str(e)
    _meta = data if isinstance(data, dict) else {}


def take_meta_error() -> str | None:
    """Lỗi đọc frames_meta.json (trả 1 lần) để UI báo cho người dùng."""
    global _meta_error
    load_meta()
    err, _meta_error = _meta_error, None
    return err


def _save_meta():
    if not _meta_loaded:
        return              # chưa đọc được file (đang bị khóa) → không ghi đè dữ liệu cũ
    try:
        fu.write_json_atomic(_META_FILE, _meta)
    except OSError:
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

# Ảnh nguồn của tờ A4 được giải mã VỪA ĐỦ cho ô (không giải mã nguyên ảnh 24 MP):
# cạnh dài = cạnh dài ảnh khi vẽ trong ô × _A4_DECODE_OVERSAMPLE, không vượt ảnh gốc
# và A4_DECODE_HARD_MAX (ảnh full trang cần tới ~5000 px mới đủ 300 DPI).
_A4_DECODE_OVERSAMPLE = 1.5
_A4_DECODE_FALLBACK_SCALE = 2.0      # khi không đọc được header ảnh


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

    def reset_geometry(self):
        """Khung cắt về mặc định (zoom, vị trí, góc xoay) — giữ độ sáng / bão hòa."""
        self.zoom = 1.0
        self.dx = 0.0
        self.dy = 0.0
        self.rotation = 0.0

    def reset_transform(self):
        """Reset ô: khung cắt + màu sắc."""
        self.reset_geometry()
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


class PtbItem:
    """Một PTB (khung PNG + ô) hoặc một tờ A4 không khung (`frame_path=None`,
    `canvas_size` px, `sheet_spec` = bố cục sheet_layout.SheetSpec của riêng tờ đó)."""

    def __init__(self, frame_path: str | None, windows: list, n_slots: int,
                 canvas_size: tuple[int, int] | None = None, sheet_spec=None):
        self.frame_path = frame_path
        self.windows = windows
        self.slots = [Slot() for _ in range(n_slots)]
        self.canvas_size = canvas_size
        self.sheet_spec = sheet_spec

    def filled(self) -> int:
        return sum(1 for s in self.slots if s.path)

    def is_partial(self) -> bool:
        return self.filled() < len(self.slots)

    def swap_slots(self, a: int, b: int):
        """Đổi chỗ 2 ô (đổi nguyên object Slot: ảnh mang theo khung cắt, màu, bản làm nét;
        hàng đợi làm nét AI bám theo object nên vẫn đúng)."""
        self.slots[a], self.slots[b] = self.slots[b], self.slots[a]


def _is_frameless(item: PtbItem) -> bool:
    return bool(item.canvas_size) and not item.frame_path


_NO_ALPHA_EXTS = (".jpg", ".jpeg", ".jfif", ".bmp")
_TRIM_PROBE_DIM = 400


def photo_content_size(src: str) -> tuple[int, int, float, float] | None:
    """(pw, ph, tw, th): kích thước file ảnh (header, đã xoay EXIF) và kích thước phần ảnh
    THẬT SỰ được vẽ (sau khi cắt viền trong suốt — frame_utils.trim_transparent_padding), cùng
    đơn vị pixel gốc. JPG/BMP không có alpha → tw, th = pw, ph (chỉ đọc header). PNG/WebP/TIFF
    → giải mã nhỏ (có cache) để biết tỉ lệ phần bị cắt; không bị cắt thì dùng đúng header."""
    size = fu.image_header_size(src) if src else None
    if not size:
        return None
    pw, ph = size
    if os.path.splitext(src)[1].lower() in _NO_ALPHA_EXTS:
        return pw, ph, float(pw), float(ph)
    img = fu.load_image_bounded(src, _TRIM_PROBE_DIM)
    if img is None:
        return pw, ph, float(pw), float(ph)
    k = max(pw, ph) / _TRIM_PROBE_DIM if max(pw, ph) > _TRIM_PROBE_DIM else 1.0
    ew, eh = pw / k, ph / k                          # kích thước khi giải mã thử, chưa cắt
    if abs(img.width() - ew) <= 1.0 and abs(img.height() - eh) <= 1.0:
        return pw, ph, float(pw), float(ph)          # không có viền trong suốt
    return pw, ph, min(pw, img.width() * k), min(ph, img.height() * k)


def slot_decode_dim(item: PtbItem, idx: int, render_scale: float = 1.0) -> int:
    """Cạnh dài (px) cần giải mã ảnh ô idx để vẽ ở tỉ lệ render_scale mà không bị mờ."""
    x0, y0, x1, y1 = item.windows[idx].bounds()
    ww, wh = x1 - x0, y1 - y0
    slot = item.slots[idx]
    rs = max(0.01, render_scale)
    size = photo_content_size(slot.source_path())
    if size:
        pw, ph, tw, th = size
        # phần ảnh thật (tw×th) được phủ kín ô; giải mã cả file nên nhân theo cạnh dài FILE
        drawn = fu.cover_base(tw, th, ww, wh, slot.rotation) * max(1.0, slot.zoom) * max(pw, ph)
        need = drawn * rs * _A4_DECODE_OVERSAMPLE
        cap = min(max(pw, ph), A4_DECODE_HARD_MAX)
    else:
        need = max(ww, wh) * rs * max(1.0, slot.zoom) * _A4_DECODE_FALLBACK_SCALE
        cap = A4_DECODE_HARD_MAX
    return max(256, min(cap, int(math.ceil(need))))


def slot_print_factor(item: PtbItem, idx: int) -> float | None:
    """Số lần ảnh GỐC của ô idx bị phóng khi in (> 1 = thiếu điểm ảnh → mờ).
    Tờ A4 tính cả giới hạn giải mã A4_DECODE_HARD_MAX. None nếu không đọc được ảnh."""
    s = item.slots[idx]
    size = photo_content_size(s.path)
    if not size:
        return None
    pw, ph, tw, th = size
    if _is_frameless(item):
        k = min(1.0, A4_DECODE_HARD_MAX / max(pw, ph))
        tw, th = tw * k, th * k
    x0, y0, x1, y1 = item.windows[idx].bounds()
    return fu.cover_base(tw, th, x1 - x0, y1 - y0, s.rotation) * max(1.0, s.zoom)


def _slot_dicts(item: PtbItem, bounded: bool = False,
                render_scale: float = 1.0) -> list:
    slot_dicts = []
    for i, s in enumerate(item.slots):
        src = s.source_path()
        if src:
            if bounded:
                img = fu.load_image_bounded(src, slot_decode_dim(item, i, render_scale))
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
        img = fu.compose_canvas(item.canvas_size, item.windows, slot_dicts, fmt)
        return fu.set_print_dpi(img, A4_PHOTO_DPI)
    return None


# ── Tờ A4 (Ghép ảnh bo góc): tạo / đặt ảnh / đổi bố cục ─────────────────────
def new_a4_photo_item(spec=None) -> PtbItem:
    """Tờ A4 trắng theo bố cục `spec` (mặc định "3×3 chuẩn")."""
    spec = spec or sl.DEFAULT_SPEC
    return PtbItem(None, sl.spec_windows(spec), spec.n_slots, sl.page_size_px(),
                   sheet_spec=spec)


def item_spec(item: PtbItem):
    """Bố cục của tờ (tờ cũ chưa có sheet_spec → 3×3 chuẩn)."""
    return item.sheet_spec or sl.DEFAULT_SPEC


def assign_paths(item: PtbItem, paths, start: int = 0, replace_start: bool = False,
                 only_empty: bool = True, keep_color: bool = True):
    """Đặt ảnh vào các ô của item, bắt đầu từ ô `start` rồi các ô kế tiếp (vòng lại đầu).

    only_empty  : chỉ điền ô trống (ô `start` vẫn được thay nếu replace_start).
    keep_color  : thay ảnh giữ độ sáng/bão hòa, chỉ đặt lại khung cắt + góc xoay.
    Trả (danh sách ô đã đặt, danh sách ảnh còn dư).
    """
    paths = list(paths)
    used: list[int] = []
    n = len(item.slots)
    if n == 0 or not paths:
        return used, paths
    start = max(0, min(n - 1, start))
    for i in list(range(start, n)) + list(range(0, start)):
        if not paths:
            break
        s = item.slots[i]
        if only_empty and s.path and not (replace_start and i == start):
            continue
        s.set_photo(paths.pop(0))
        if keep_color:
            s.reset_geometry()
        else:
            s.reset_transform()
        used.append(i)
    return used, paths


def _photo_size_for_clamp(slot: Slot) -> tuple[float, float] | None:
    """Kích thước phần ảnh được vẽ (đúng tỉ lệ) để giới hạn kéo ảnh mà không mở editor."""
    size = photo_content_size(slot.source_path())
    return size[2:] if size else None


def clamp_slot_to_window(slot: Slot, window, inset: float = 2.0):
    """Như StripCanvas.clamp_slot nhưng dùng được cho tờ KHÔNG mở trong editor."""
    size = _photo_size_for_clamp(slot)
    if not size:
        return
    x0, y0, x1, y1 = window.bounds()
    slot.zoom, slot.dx, slot.dy = fu.clamp_transform(
        size[0], size[1], x1 - x0, y1 - y0, slot.zoom, slot.dx, slot.dy,
        slot.rotation, ZOOM_MIN, ZOOM_MAX, inset)


def _migrate_slot(slot: Slot, old_win, new_win):
    """Ô đổi kích thước: dời ảnh theo tỉ lệ (giữ đúng khung cắt khi cùng tỉ lệ ô) + giới hạn."""
    if not slot.path:
        return
    ox0, oy0, ox1, oy1 = old_win.bounds()
    nx0, ny0, nx1, ny1 = new_win.bounds()
    ow, oh, nw, nh = ox1 - ox0, oy1 - oy0, nx1 - nx0, ny1 - ny0
    if (ow, oh) == (nw, nh):
        return                              # chỉ đổi vị trí ô → dx/dy vẫn đúng
    size = _photo_size_for_clamp(slot)
    if size:
        k = (fu.cover_base(size[0], size[1], nw, nh, slot.rotation)
             / fu.cover_base(size[0], size[1], ow, oh, slot.rotation))
        slot.dx *= k
        slot.dy *= k
    else:
        slot.dx = slot.dy = 0.0
    clamp_slot_to_window(slot, new_win)


def overflow_slots(item: PtbItem, n_slots: int) -> list[tuple[int, Slot]]:
    """Các ô có ảnh nằm ngoài `n_slots` ô đầu (sẽ thừa khi tờ đổi sang bố cục ít ô hơn)."""
    return [(k, s) for k, s in enumerate(item.slots) if k >= n_slots and s.path]


def retarget_sheet(item: PtbItem, spec) -> list:
    """Đổi bố cục 1 tờ tại chỗ. Ô thừa có ảnh (khi số ô giảm) được trả về dạng
    [(Slot, ô cũ)] để nơi gọi chuyển sang tờ mới — Slot được DI CHUYỂN, không sao chép."""
    new_wins = sl.spec_windows(spec)
    n = len(new_wins)
    old_wins = item.windows
    overflow = [(s, old_wins[k]) for k, s in overflow_slots(item, n)]
    kept = item.slots[:n]
    for i, s in enumerate(kept):
        _migrate_slot(s, old_wins[i], new_wins[i])
    while len(kept) < n:
        kept.append(Slot())
    item.windows, item.slots, item.sheet_spec = new_wins, kept, spec
    return overflow


def pack_slots(pairs: list, spec) -> list[PtbItem]:
    """Xếp các [(Slot, ô cũ)] lần lượt vào tờ mới theo `spec`."""
    items = []
    per = max(1, spec.n_slots)
    for start in range(0, len(pairs), per):
        it = new_a4_photo_item(spec)
        for j, (slot, old_win) in enumerate(pairs[start:start + per]):
            _migrate_slot(slot, old_win, it.windows[j])
            it.slots[j] = slot
        items.append(it)
    return items


def make_sheets(paths, spec) -> list[PtbItem]:
    """Xếp ảnh lần lượt vào các tờ A4 mới theo bố cục `spec`."""
    paths = list(paths)
    out = []
    while paths:
        item = new_a4_photo_item(spec)
        _, paths = assign_paths(item, paths, 0, keep_color=False)
        out.append(item)
    return out


def apply_sheet_spec(items: list, indices, spec, keep_overflow: bool = True) -> list:
    """Áp bố cục `spec` cho các tờ `indices`, trả DANH SÁCH TỜ MỚI (không mất ảnh).

    - Tờ trắng hoặc tờ có số ô KHÔNG đổi: đổi bố cục tại chỗ (giữ nguyên vị trí ảnh).
    - Tờ có ảnh mà số ô đổi: mỗi CỤM tờ liền nhau như vậy được dồn ảnh theo thứ tự (tờ → ô)
      vào các tờ mới đặt đúng chỗ cụm đó → ảnh không nhảy qua tờ khác cụm / tờ trắng.
      Cụm chỉ 1 tờ: đổi tại chỗ, ảnh thừa (khi bớt ô) → tờ mới ngay sau
      (hoặc bỏ nếu keep_overflow=False).
    """
    group = {i for i in indices if 0 <= i < len(items)}
    if not group:
        return list(items)
    n = spec.n_slots
    out: list = []
    run: list = []

    def flush():
        if len(run) == 1:
            it = run[0]
            over = retarget_sheet(it, spec)
            out.append(it)
            if over and keep_overflow:
                out.extend(pack_slots(over, spec))
        elif run:
            pairs = [(s, it.windows[k]) for it in run for k, s in enumerate(it.slots) if s.path]
            out.extend(pack_slots(pairs, spec))
        run.clear()

    for i, it in enumerate(items):
        if i in group and it.filled() and len(it.slots) != n:
            run.append(it)
            continue
        flush()
        if i in group:
            retarget_sheet(it, spec)            # cùng số ô / tờ trắng → không có ô thừa
        out.append(it)
    flush()
    return out


def snapshot_items(items: list, indices=None):
    """Ảnh chụp trạng thái để hoàn tác 1 bước đổi bố cục: thứ tự tờ + bố cục, danh sách ô
    và khung cắt (zoom/dx/dy/góc xoay) của các tờ `indices` (mặc định: mọi tờ)."""
    idx = range(len(items)) if indices is None else sorted(set(indices))
    states = []
    for i in idx:
        if 0 <= i < len(items):
            it = items[i]
            states.append((it, it.windows, it.sheet_spec, list(it.slots),
                           [(s, s.zoom, s.dx, s.dy, s.rotation) for s in it.slots]))
    return list(items), states


def restore_snapshot(snap) -> list:
    """Khôi phục ảnh chụp của snapshot_items (giới hạn lại ô cho chắc không hở nền)."""
    items, states = snap
    for it, wins, spec, slots, vals in states:
        it.windows, it.sheet_spec, it.slots = wins, spec, slots
        for s, z, dx, dy, rot in vals:
            s.zoom, s.dx, s.dy, s.rotation = z, dx, dy, rot
        for s, w in zip(slots, wins):
            if s.path:
                clamp_slot_to_window(s, w)
    return list(items)


# ── Ảnh đầu vào: kéo thả / dán ──────────────────────────────────────────────
def is_image_path(path: str) -> bool:
    return os.path.splitext(path)[1].lower() in IMAGE_EXTS


def is_readable_image(path: str) -> bool:
    """Đuôi ảnh hỗ trợ VÀ đọc được header — loại file hỏng / 0 byte / HEIC bị đổi đuôi .jpg
    (đặt vào ô sẽ in ra ô trắng mà không báo lỗi). Chỉ đọc header, có cache."""
    return is_image_path(path) and fu.image_header_size(path) is not None


def _natural_key(path: str):
    parts = re.split(r"(\d+)", os.path.basename(path).casefold())
    return [int(p) if i % 2 else p for i, p in enumerate(parts)]


def collect_image_paths(paths) -> tuple[list[str], list[str]]:
    """Đường dẫn được thả/dán → (ảnh hợp lệ, mục bị bỏ qua).
    Thư mục: lấy ảnh nằm ngay trong đó (không quét thư mục con); ảnh định dạng không hỗ trợ
    (HEIC, RAW…) hoặc không đọc được (`is_readable_image`) tính là bị bỏ qua, file khác
    (Thumbs.db…) lặng lẽ bỏ. Sắp xếp tên kiểu tự nhiên (IMG_2 trước IMG_10) theo từng thư mục."""
    images, rejected = [], []
    for p in paths:
        if os.path.isdir(p):
            try:
                names = os.listdir(p)
            except OSError:
                rejected.append(p)
                continue
            for f in names:
                fp = os.path.join(p, f)
                if not os.path.isfile(fp):
                    continue
                if is_image_path(fp):
                    (images if is_readable_image(fp) else rejected).append(fp)
                elif os.path.splitext(f)[1].lower() in UNSUPPORTED_PHOTO_EXTS:
                    rejected.append(fp)          # vd ảnh HEIC iPhone → báo cho người dùng
        elif os.path.isfile(p) and is_readable_image(p):
            images.append(p)
        else:
            rejected.append(p)
    images.sort(key=lambda q: (os.path.dirname(q).casefold(), _natural_key(q)))
    return images, rejected


def save_pasted_image(img: QImage) -> str | None:
    """Lưu ảnh dán từ clipboard (không có file gốc) thành PNG trong PASTE_DIR."""
    if img is None or img.isNull():
        return None
    try:
        os.makedirs(PASTE_DIR, exist_ok=True)
    except OSError:
        return None
    path = fu.unique_path(os.path.join(PASTE_DIR, time.strftime("dan_%Y%m%d_%H%M%S.png")))
    return path if img.save(path, "PNG") else None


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
