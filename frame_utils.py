"""
frame_utils.py — Pure logic for photobooth-strip compositing (no Qt widgets).

A photobooth frame is a PNG with several transparent rectangular "windows"
stacked vertically. Photos are drawn BEHIND the frame and show through those
windows; the frame (opaque borders/branding) is painted on top.

Public API:
    detect_windows(path)                       -> list[(x0,y0,x1,y1)]  (top->bottom)
    cover_fit(pw, ph, ww, wh)                  -> (scale, off_x, off_y)
    compose_strip(frame_img, windows, slots, fmt) -> QImage
    compose_canvas(size, windows, slots, fmt)  -> QImage
    compose_canvas_scaled(source_size, target_size, windows, slots, fmt) -> QImage
    load_image(path)                           -> QImage (ARGB32) or None
    load_image_bounded(path, max_dim)          -> bounded QImage or None
    load_image_preview(path, max_dim)          -> bounded QImage for UI preview
    adjust_photo(img, brightness, saturation)  -> QImage (mỗi giá trị -100..100)
    draw_slots(painter, windows, slots)        -> vẽ ảnh vào các ô (dùng chung mọi đường render)
"""
import os
import sys
import json
import math
from collections import OrderedDict

from PyQt6.QtCore import Qt, QRect, QRectF, QPointF, QSizeF
from PyQt6.QtGui import QImage, QPainter, QImageReader


# ──────────────────────────────────────────────
# Window detection (transparency-profile bands)
# ──────────────────────────────────────────────
_ALPHA_TH = 16          # alpha <= this counts as "transparent"
_ROW_FRAC = 0.30        # row is a window-row if >30% of sampled px transparent
_COL_FRAC = 0.30
_MIN_BAND_FRAC = 0.03   # ignore bands shorter than 3% of height
# grow each auto-detected window by this fraction of its size (split evenly on
# both sides), clamped to the frame. The frame is painted on top so the extra
# bleed hides under the border and closes thin transparent seams at the edges.
_EXPAND_FRAC = 0.05
_BOUNDED_CACHE_MAX_BYTES = 160 * 1024 * 1024
_bounded_cache: OrderedDict[tuple[str, float, int], tuple[QImage, int]] = OrderedDict()
_bounded_cache_bytes = 0

if getattr(sys, "frozen", False):
    _BASE = os.path.dirname(sys.executable)
else:
    _BASE = os.path.dirname(os.path.abspath(__file__))
_CACHE_FILE = os.path.join(_BASE, "frames_cache.json")
_mem_cache: dict = {}      # filename -> {"mtime":..., "windows":[...]}
_cache_loaded = False


def _load_cache():
    global _cache_loaded, _mem_cache
    if _cache_loaded:
        return
    _cache_loaded = True
    try:
        with open(_CACHE_FILE, "r", encoding="utf-8") as f:
            _mem_cache = json.load(f)
    except Exception:
        _mem_cache = {}


def _save_cache():
    try:
        with open(_CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(_mem_cache, f)
    except Exception:
        pass


def detect_windows(path: str) -> list[tuple[int, int, int, int]]:
    """
    Detect transparent rectangular windows in a frame PNG.
    Returns list of (x0, y0, x1, y1) sorted top->bottom. Results are cached
    on disk keyed by filename + mtime.
    """
    _load_cache()
    key = os.path.basename(path)
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        mtime = 0

    cached = _mem_cache.get(key)
    if cached and abs(cached.get("mtime", -1) - mtime) < 1e-6:
        return [tuple(w) for w in cached["windows"]]

    windows = _detect_windows_impl(path)
    _mem_cache[key] = {"mtime": mtime, "windows": windows}
    _save_cache()
    return [tuple(w) for w in windows]


def forget_cache(path: str):
    """Drop the cached auto-detection for a frame (e.g. when it is deleted)."""
    _load_cache()
    key = os.path.basename(path)
    if key in _mem_cache:
        del _mem_cache[key]
        _save_cache()


def _detect_windows_impl(path: str) -> list[list[int]]:
    img = QImage(path)
    if img.isNull():
        return []
    img = img.convertToFormat(QImage.Format.Format_ARGB32)
    W, H = img.width(), img.height()
    if W == 0 or H == 0:
        return []

    # If the image has no alpha variation at all, treat as no windows.
    # Sample columns / rows for speed on large frames.
    xs = list(range(0, W, max(1, W // 120)))

    def alpha(x, y):
        return img.pixelColor(x, y).alpha()

    # Per-row transparent fraction
    row_is_win = [False] * H
    for y in range(H):
        t = 0
        for x in xs:
            if alpha(x, y) <= _ALPHA_TH:
                t += 1
        if t / len(xs) > _ROW_FRAC:
            row_is_win[y] = True

    # Group contiguous window-rows into vertical bands
    bands = []
    start = None
    min_band = H * _MIN_BAND_FRAC
    for y in range(H):
        if row_is_win[y]:
            if start is None:
                start = y
        else:
            if start is not None:
                if y - start > min_band:
                    bands.append((start, y))
                start = None
    if start is not None and H - start > min_band:
        bands.append((start, H))

    # For each band, find horizontal extent via column transparency
    windows = []
    for (y0, y1) in bands:
        ys = list(range(y0, y1, max(1, (y1 - y0) // 60)))
        left = None
        right = None
        for x in range(W):
            t = 0
            for y in ys:
                if alpha(x, y) <= _ALPHA_TH:
                    t += 1
            if t / len(ys) > _COL_FRAC:
                if left is None:
                    left = x
                right = x
        if left is not None and right is not None and right > left:
            windows.append([left, y0, right, y1])

    windows = [_expand_window(w, W, H) for w in windows]
    windows.sort(key=lambda w: w[1])
    return windows


def _expand_window(win: list[int], W: int, H: int) -> list[int]:
    """Grow a window by _EXPAND_FRAC of its size (centered), clamped to frame."""
    x0, y0, x1, y1 = win
    mx = (x1 - x0) * _EXPAND_FRAC / 2.0
    my = (y1 - y0) * _EXPAND_FRAC / 2.0
    return [
        max(0, int(round(x0 - mx))),
        max(0, int(round(y0 - my))),
        min(W, int(round(x1 + mx))),
        min(H, int(round(y1 + my))),
    ]


# ──────────────────────────────────────────────
# Cover-fit transform
# ──────────────────────────────────────────────
def cover_fit(pw: int, ph: int, ww: float, wh: float) -> tuple[float, float, float]:
    """
    Compute the base 'cover' transform that fills a window (ww x wh) with a
    photo (pw x ph), cropping overflow, centered.
    Returns (scale, off_x, off_y) where off is the photo's top-left relative
    to the window's top-left (window-local coords).
    """
    if pw <= 0 or ph <= 0:
        return 1.0, 0.0, 0.0
    scale = max(ww / pw, wh / ph)
    sw = pw * scale
    sh = ph * scale
    off_x = (ww - sw) / 2.0
    off_y = (wh - sh) / 2.0
    return scale, off_x, off_y


# ──────────────────────────────────────────────
# Compositing
# ──────────────────────────────────────────────
def trim_transparent_padding(img: QImage,
                             alpha_threshold: int = _ALPHA_TH) -> QImage:
    """Crop fully transparent padding around PNG-like images.

    Many printable card PNGs are exported on a large transparent canvas. If that
    full canvas is cover-fitted into a slot, the visible card appears tiny or
    far from the target position. Trimming makes fit/crop use the actual content
    bounds while leaving ordinary JPG/opaque images unchanged.
    """
    if img.isNull():
        return img
    has_alpha = img.hasAlphaChannel()
    img = img.convertToFormat(QImage.Format.Format_ARGB32)
    if not has_alpha:
        return img

    w, h = img.width(), img.height()
    left, top, right, bottom = w, h, -1, -1
    for y in range(h):
        row_left, row_right = None, None
        for x in range(w):
            if img.pixelColor(x, y).alpha() > alpha_threshold:
                if row_left is None:
                    row_left = x
                row_right = x
        if row_left is not None:
            left = min(left, row_left)
            right = max(right, row_right)
            top = min(top, y)
            bottom = y

    if right < left or bottom < top:
        return img
    if left == 0 and top == 0 and right == w - 1 and bottom == h - 1:
        return img
    return img.copy(QRect(left, top, right - left + 1, bottom - top + 1))


def _image_bytes(img: QImage) -> int:
    return img.sizeInBytes() if hasattr(img, "sizeInBytes") else img.bytesPerLine() * img.height()


def _bounded_cache_key(path: str, max_dim: int) -> tuple[str, float, int]:
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        mtime = 0.0
    return os.path.abspath(path), mtime, max_dim


def _bounded_cache_get(path: str, max_dim: int) -> QImage | None:
    key = _bounded_cache_key(path, max_dim)
    hit = _bounded_cache.get(key)
    if hit is None:
        return None
    _bounded_cache.move_to_end(key)
    return hit[0]


def _bounded_cache_put(path: str, max_dim: int, img: QImage):
    global _bounded_cache_bytes
    key = _bounded_cache_key(path, max_dim)
    if key in _bounded_cache:
        _, old_size = _bounded_cache.pop(key)
        _bounded_cache_bytes -= old_size
    size = _image_bytes(img)
    _bounded_cache[key] = (img, size)
    _bounded_cache_bytes += size
    while _bounded_cache_bytes > _BOUNDED_CACHE_MAX_BYTES and _bounded_cache:
        _, (_, old_size) = _bounded_cache.popitem(last=False)
        _bounded_cache_bytes -= old_size


def load_image(path: str) -> QImage | None:
    rdr = QImageReader(path)
    rdr.setAutoTransform(True)
    img = rdr.read()
    if img.isNull():
        img = QImage(path)
    if img.isNull():
        return None
    return trim_transparent_padding(img)


def load_image_bounded(path: str, max_dim: int) -> QImage | None:
    """Load an image while decoding it no larger than max_dim on either side."""
    cached = _bounded_cache_get(path, max_dim)
    if cached is not None:
        return cached
    rdr = QImageReader(path)
    rdr.setAutoTransform(True)
    osz = rdr.size()
    old_limit = QImageReader.allocationLimit()
    raised_limit = False
    if max_dim > 0 and osz.isValid() and (osz.width() > max_dim or osz.height() > max_dim):
        rdr.setScaledSize(osz.scaled(max_dim, max_dim, Qt.AspectRatioMode.KeepAspectRatio))
        original_mb = math.ceil(osz.width() * osz.height() * 4 / 1024 / 1024)
        if original_mb > old_limit:
            QImageReader.setAllocationLimit(min(original_mb + 32, 1024))
            raised_limit = True
    try:
        img = rdr.read()
    finally:
        if raised_limit:
            QImageReader.setAllocationLimit(old_limit)
    if img.isNull():
        return None
    img = trim_transparent_padding(img)
    _bounded_cache_put(path, max_dim, img)
    return img


def load_image_preview(path: str, max_dim: int = 1800) -> QImage | None:
    """Load a bounded-size preview image for interactive editing."""
    return load_image_bounded(path, max_dim)


# ──────────────────────────────────────────────
# Photo colour adjustments (brightness + saturation)
# ──────────────────────────────────────────────
_ADJUST_CACHE_MAX = 24
_adjust_cache: OrderedDict[tuple[int, int, int], QImage] = OrderedDict()


def _brightness_lut(value: int) -> list[int]:
    # gamma curve: +100 → gamma 0.5 (sáng hơn), -100 → gamma 2.0 (tối hơn);
    # đen/trắng giữ nguyên, chỉ tông giữa thay đổi → ảnh in không bị bạc.
    gamma = 2.0 ** (-value / 100.0)
    return [min(255, max(0, round(255.0 * (i / 255.0) ** gamma))) for i in range(256)]


def _clamp_adjust(value) -> int:
    return int(round(max(-100.0, min(100.0, value or 0.0))))


def adjust_photo(img: QImage, brightness: float = 0.0,
                 saturation: float = 0.0) -> QImage:
    """Return a colour-adjusted copy of img (each value -100..100, 0 = unchanged).

    brightness: gamma curve on R/G/B. saturation: -100 = grayscale, +100 = 2x
    colour (Pillow ImageEnhance.Color). Alpha is preserved. Work happens in C
    (Pillow); results are LRU-cached by (image, values) so re-rendering the
    canvas while panning/zooming does not redo it.
    """
    b, s = _clamp_adjust(brightness), _clamp_adjust(saturation)
    if (b == 0 and s == 0) or img is None or img.isNull():
        return img
    key = (img.cacheKey(), b, s)
    hit = _adjust_cache.get(key)
    if hit is not None:
        _adjust_cache.move_to_end(key)
        return hit

    from PIL import Image, ImageEnhance
    src = img.convertToFormat(QImage.Format.Format_RGBA8888)
    ptr = src.constBits()
    ptr.setsize(src.sizeInBytes())
    pil = Image.frombuffer("RGBA", (src.width(), src.height()), bytes(ptr),
                           "raw", "RGBA", src.bytesPerLine(), 1)
    if s:
        pil = ImageEnhance.Color(pil).enhance(1.0 + s / 100.0)
    if b:
        lut = _brightness_lut(b)
        pil = pil.point(lut * 3 + list(range(256)))     # alpha giữ nguyên
    data = pil.tobytes("raw", "RGBA")
    res = QImage(data, pil.width, pil.height, pil.width * 4,
                 QImage.Format.Format_RGBA8888).copy()
    _adjust_cache[key] = res
    while len(_adjust_cache) > _ADJUST_CACHE_MAX:
        _adjust_cache.popitem(last=False)
    return res


def draw_slots(painter: QPainter, windows: list, slots: list):
    """Draw slot images clipped to their windows using cover-fit + zoom + pan."""
    for win, slot in zip(windows, slots):
        if not slot or slot.get("image") is None:
            continue
        # `win` is a Shape (has .bounds()/.clip_path()) or a legacy (x0,y0,x1,y1)
        # tuple. Cover-fit / zoom / pan use the bounding box; the photo is then
        # clipped to the shape's path so non-rectangular regions mask correctly.
        if hasattr(win, "bounds"):
            x0, y0, x1, y1 = win.bounds()
            clip = win.clip_path()
        else:
            x0, y0, x1, y1 = win
            clip = None
        ww, wh = x1 - x0, y1 - y0
        photo = adjust_photo(slot["image"], slot.get("brightness", 0.0),
                             slot.get("saturation", 0.0))
        pw, ph = photo.width(), photo.height()

        rotation = slot.get("rotation", 0.0)
        if rotation:
            rad = math.radians(rotation)
            c = abs(math.cos(rad))
            s = abs(math.sin(rad))
            base_scale = max((ww * c + wh * s) / pw, (ww * s + wh * c) / ph)
        else:
            base_scale, base_ox, base_oy = cover_fit(pw, ph, ww, wh)
        scale = base_scale * slot.get("zoom", 1.0)
        sw = pw * scale
        sh = ph * scale

        painter.save()
        if clip is not None:
            painter.setClipPath(clip)
        else:
            painter.setClipRect(QRectF(x0, y0, ww, wh))
        cx = x0 + ww / 2.0 + slot.get("dx", 0.0)
        cy = y0 + wh / 2.0 + slot.get("dy", 0.0)
        painter.translate(cx, cy)
        if rotation:
            painter.rotate(rotation)
        dest = QRectF(QPointF(-sw / 2.0, -sh / 2.0), QSizeF(sw, sh))
        painter.drawImage(dest, photo)
        painter.restore()


def compose_strip(frame_img: QImage,
                  windows: list,
                  slots: list,
                  fmt: str = "PNG") -> QImage:
    """
    Render photos behind the frame, clipped per-window, frame on top.

    frame_img : ARGB32 QImage of the frame.
    windows   : list of (x0,y0,x1,y1) in frame pixel coords.
    slots     : list parallel to windows; each is either None or a dict:
                { "image": QImage, "zoom": float, "dx": float, "dy": float,
                  "rotation": float }
                where zoom multiplies the cover scale, rotation is degrees,
                and (dx,dy) shift the photo center in frame pixels.
    fmt       : "PNG" (transparent bg) or "JPG" (white bg).
    """
    out_w, out_h = frame_img.width(), frame_img.height()
    fmt_flag = QImage.Format.Format_ARGB32 if fmt == "PNG" else QImage.Format.Format_RGB32
    result = QImage(out_w, out_h, fmt_flag)
    result.fill(Qt.GlobalColor.transparent if fmt == "PNG" else Qt.GlobalColor.white)

    painter = QPainter(result)
    painter.setRenderHints(
        QPainter.RenderHint.Antialiasing |
        QPainter.RenderHint.SmoothPixmapTransform
    )

    draw_slots(painter, windows, slots)

    # frame on top
    painter.drawImage(QRectF(0, 0, out_w, out_h), frame_img)
    painter.end()
    return result


def compose_canvas(size: tuple[int, int],
                   windows: list,
                   slots: list,
                   fmt: str = "PNG",
                   bg=Qt.GlobalColor.white) -> QImage:
    """Render photos clipped into windows on a plain canvas without a frame overlay."""
    out_w, out_h = size
    fmt_flag = QImage.Format.Format_ARGB32 if fmt == "PNG" else QImage.Format.Format_RGB32
    result = QImage(out_w, out_h, fmt_flag)
    result.fill(bg)

    painter = QPainter(result)
    painter.setRenderHints(
        QPainter.RenderHint.Antialiasing |
        QPainter.RenderHint.SmoothPixmapTransform
    )
    draw_slots(painter, windows, slots)
    painter.end()
    return result


def compose_canvas_scaled(source_size: tuple[int, int],
                          target_size: tuple[int, int],
                          windows: list,
                          slots: list,
                          fmt: str = "PNG",
                          bg=Qt.GlobalColor.white) -> QImage:
    """Render a plain canvas preview at target size using source-space windows.

    This keeps export quality untouched while avoiding full A4 300-DPI renders
    for UI previews and thumbnails.
    """
    src_w, src_h = source_size
    out_w, out_h = target_size
    out_w, out_h = max(1, int(out_w)), max(1, int(out_h))
    fmt_flag = QImage.Format.Format_ARGB32 if fmt == "PNG" else QImage.Format.Format_RGB32
    result = QImage(out_w, out_h, fmt_flag)
    result.fill(bg)

    painter = QPainter(result)
    painter.setRenderHints(
        QPainter.RenderHint.Antialiasing |
        QPainter.RenderHint.SmoothPixmapTransform
    )
    if src_w > 0 and src_h > 0:
        painter.scale(out_w / src_w, out_h / src_h)
        draw_slots(painter, windows, slots)
    painter.end()
    return result
