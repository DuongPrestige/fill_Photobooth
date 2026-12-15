"""
enhance.py — Làm nét ảnh bằng AI chạy local (Real-ESRGAN ncnn-vulkan). Logic thuần, KHÔNG UI.

Engine là chương trình ngoài `tools/realesrgan/realesrgan-ncnn-vulkan.exe` (+ `models/`),
đặt cạnh exe của app (không nhúng vào exe onefile). Chạy trên GPU qua Vulkan.
Module này chỉ: tìm engine, dựng lệnh, chuẩn bị ảnh vào, xử lý ảnh ra, quản lý cache,
tính hệ số phóng khi in. Việc chạy tiến trình nền + tiến độ nằm ở `ui/enhance_runner.py`.

Luồng 1 ảnh:
    prepare_input(src, tmp_in)            # đọc đúng chiều EXIF, thu nhỏ ≤ INPUT_MAX_SIDE, lưu PNG
    build_command(tmp_in, tmp_out)        # realesrgan-ncnn-vulkan -s 4 (in "xx.xx%" ra stderr)
    finalize_output(src, tmp_out, level)  # trộn theo mức, giới hạn OUTPUT_MAX_SIDE, lưu JPG cache
"""
import os
import re
import hashlib

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QImage, QImageReader, QPainter

from constants import (
    ENHANCE_ENGINE_DIR, ENHANCE_CACHE_DIR, ENHANCE_CACHE_MAX_BYTES,
)

ENGINE_EXE = "realesrgan-ncnn-vulkan.exe"
MODEL = "realesrgan-x4plus"          # model ảnh chụp thật (có sẵn trong gói chính thức)
SCALE = 4
INPUT_MAX_SIDE = 1024                # ảnh vào lớn hơn → thu nhỏ (giữ tốc độ GPU)
OUTPUT_MAX_SIDE = 4096               # ảnh ra lớn hơn → thu nhỏ (giữ RAM/cache)

# Mức làm nét: tỉ lệ ảnh AI trộn với ảnh phóng to thường (Nhẹ = bớt "vẽ lại").
LEVELS = {"strong": 1.0, "light": 0.5}
LEVEL_LABELS = {"light": "Nhẹ", "strong": "Mạnh"}

# Ngưỡng hệ số phóng khi in (ảnh bị kéo giãn bao nhiêu lần trong ô).
FACTOR_OK = 1.05                     # ≤ ngưỡng này: đủ nét
FACTOR_WARN = 1.6                    # > ngưỡng này: rất mờ

_PCT_RE = re.compile(r"(\d+(?:\.\d+)?)%")


# ── engine ───────────────────────────────────────────────────────────────────
def engine_path() -> str | None:
    exe = os.path.join(ENHANCE_ENGINE_DIR, ENGINE_EXE)
    model = os.path.join(ENHANCE_ENGINE_DIR, "models", MODEL + ".param")
    return exe if os.path.isfile(exe) and os.path.isfile(model) else None


def available() -> bool:
    return engine_path() is not None


def build_command(in_path: str, out_path: str) -> tuple[str, list[str]]:
    """(program, args) cho QProcess. GPU mặc định của ncnn ưu tiên card rời."""
    exe = engine_path()
    if exe is None:
        raise FileNotFoundError("Không tìm thấy engine làm nét AI")
    return exe, ["-i", in_path, "-o", out_path, "-n", MODEL,
                 "-s", str(SCALE), "-f", "png",
                 "-m", os.path.join(ENHANCE_ENGINE_DIR, "models")]


def parse_progress(text: str) -> float | None:
    """Lấy % cuối cùng trong đoạn stderr của engine (vd '25.00%'), hoặc None."""
    found = _PCT_RE.findall(text)
    return float(found[-1]) if found else None


# ── kích thước & hệ số phóng ────────────────────────────────────────────────
def image_size(path: str) -> tuple[int, int] | None:
    """Kích thước ảnh đã xoay theo EXIF, đọc header (không giải mã cả ảnh)."""
    rdr = QImageReader(path)
    rdr.setAutoTransform(True)
    sz = rdr.size()
    if not sz.isValid():
        return None
    w, h = sz.width(), sz.height()
    if rdr.transformation().value & 0x4:          # TransformationRotate90 → đổi cạnh
        w, h = h, w
    return w, h


def upsample_factor(pw: int, ph: int, ww: float, wh: float,
                    zoom: float = 1.0, rotation: float = 0.0) -> float:
    """Số lần ảnh (pw×ph) bị phóng to khi lấp ô (ww×wh) — cùng công thức cover-fit
    của frame_utils.draw_slots. > 1 nghĩa là ảnh thiếu điểm ảnh → in ra bị mờ."""
    import math
    if pw <= 0 or ph <= 0:
        return 0.0
    if rotation:
        rad = math.radians(rotation)
        c, s = abs(math.cos(rad)), abs(math.sin(rad))
        base = max((ww * c + wh * s) / pw, (ww * s + wh * c) / ph)
    else:
        base = max(ww / pw, wh / ph)
    return base * max(1.0, zoom)


# ── cache ────────────────────────────────────────────────────────────────────
def cache_path(src: str, level: str) -> str:
    try:
        st = os.stat(src)
        sig = f"{os.path.abspath(src)}|{st.st_mtime_ns}|{st.st_size}"
    except OSError:
        sig = os.path.abspath(src)
    key = hashlib.sha1(f"{sig}|{MODEL}|{level}|{INPUT_MAX_SIDE}".encode("utf-8")).hexdigest()
    return os.path.join(ENHANCE_CACHE_DIR, key[:20] + ".jpg")


def cached(src: str, level: str) -> str | None:
    p = cache_path(src, level)
    return p if os.path.isfile(p) else None


def prune_cache(max_bytes: int = ENHANCE_CACHE_MAX_BYTES):
    """Xóa file cache cũ nhất khi tổng dung lượng vượt giới hạn."""
    if not os.path.isdir(ENHANCE_CACHE_DIR):
        return
    files = []
    for f in os.listdir(ENHANCE_CACHE_DIR):
        p = os.path.join(ENHANCE_CACHE_DIR, f)
        if os.path.isfile(p):
            st = os.stat(p)
            files.append((st.st_mtime, st.st_size, p))
    total = sum(s for _, s, _ in files)
    for _, size, p in sorted(files):
        if total <= max_bytes:
            break
        try:
            os.remove(p)
            total -= size
        except OSError:
            pass


def clear_cache() -> int:
    """Xóa toàn bộ cache làm nét, trả về số file đã xóa."""
    n = 0
    if os.path.isdir(ENHANCE_CACHE_DIR):
        for f in os.listdir(ENHANCE_CACHE_DIR):
            try:
                os.remove(os.path.join(ENHANCE_CACHE_DIR, f))
                n += 1
            except OSError:
                pass
    return n


# ── ảnh vào / ảnh ra ─────────────────────────────────────────────────────────
def _load_oriented(path: str) -> QImage | None:
    rdr = QImageReader(path)
    rdr.setAutoTransform(True)         # engine không đọc EXIF → xoay trước
    img = rdr.read()
    return None if img.isNull() else img


def _fit(img: QImage, max_side: int) -> QImage:
    if max(img.width(), img.height()) <= max_side:
        return img
    return img.scaled(max_side, max_side, Qt.AspectRatioMode.KeepAspectRatio,
                      Qt.TransformationMode.SmoothTransformation)


def prepare_input(src: str, tmp_in: str) -> bool:
    """Ảnh gốc → PNG đã xoay đúng chiều, cạnh dài ≤ INPUT_MAX_SIDE, nền phẳng (không alpha)."""
    img = _load_oriented(src)
    if img is None:
        return False
    img = _fit(img, INPUT_MAX_SIDE).convertToFormat(QImage.Format.Format_RGB32)
    os.makedirs(os.path.dirname(tmp_in), exist_ok=True)
    return img.save(tmp_in, "PNG")


def finalize_output(src: str, tmp_out: str, level: str) -> str | None:
    """Ảnh AI ×4 → trộn theo mức → giới hạn OUTPUT_MAX_SIDE → lưu cache JPG. Trả đường dẫn."""
    ai = QImage(tmp_out)
    if ai.isNull():
        return None
    ai = _fit(ai, OUTPUT_MAX_SIDE).convertToFormat(QImage.Format.Format_RGB32)
    weight = LEVELS.get(level, 1.0)
    if weight < 1.0:
        orig = _load_oriented(src)
        if orig is not None:
            plain = orig.scaled(ai.width(), ai.height(),
                                Qt.AspectRatioMode.IgnoreAspectRatio,
                                Qt.TransformationMode.SmoothTransformation)
            p = QPainter(ai)
            p.setOpacity(1.0 - weight)            # phủ ảnh phóng to thường lên ảnh AI
            p.drawImage(0, 0, plain)
            p.end()
    out = cache_path(src, level)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    if not ai.save(out, "JPG", 95):
        return None
    prune_cache()
    return out
