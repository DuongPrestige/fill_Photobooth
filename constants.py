import sys
import os

if getattr(sys, "frozen", False):
    BASE = os.path.dirname(sys.executable)
else:
    BASE = os.path.dirname(os.path.abspath(__file__))

FRAMES_DIR = os.path.join(BASE, "frames")
OUTPUT_DIR = os.path.join(BASE, "output")

# ── Phiên bản + cập nhật (GitHub Releases) ───────────────────────────────────
# Tăng APP_VERSION trước mỗi lần phát hành; tag release trên GitHub = "v" + APP_VERSION.
APP_VERSION = "1.6.0"
UPDATE_REPO = "DuongPrestige/fill_Photobooth"   # repo phải công khai để máy khác đọc được
APP_EXE_NAME = "PhotoboothComposer.exe"         # tên exe cố định trong gói phát hành

# ── Làm nét AI (Real-ESRGAN ncnn-vulkan, chạy local trên GPU) ─────────────────
# Engine KHÔNG nhúng vào exe: đặt thư mục tools/realesrgan/ cạnh exe (xem AGENTS.md).
ENHANCE_ENGINE_DIR = os.path.join(BASE, "tools", "realesrgan")
ENHANCE_CACHE_DIR = os.path.join(BASE, "cache", "enhanced")
ENHANCE_CACHE_MAX_BYTES = 2 * 1024 ** 3      # 2 GB, vượt thì xóa file cũ nhất

SLOTS_PER_PTB = 4
ACCENT = "#0078d4"
GREEN = "#107c41"

# zoom multiplier relative to cover scale. 1.0 = exactly fills window (minimum)
ZOOM_MIN = 1.0
ZOOM_MAX = 4.0

# photobooth strip aspect (height / width) ≈ 2650/880
STRIP_ASPECT = 3.011
OV_COLS = 5           # PTBs per row in the overview grid
OV_MASTER_W = 320     # thumbnail width for overview tiles

# ── PDF A4 export (chức năng bổ sung, BatchMode) ─────────────────────────────
# Tách riêng để chỉnh nhanh khổ giấy / lề / kích thước strip in.
PDF_DPI = 300                       # độ phân giải render PDF (in màu chất lượng cao)
A4_W_MM, A4_H_MM = 210.0, 297.0     # khổ A4 dọc
PDF_PAGE_MARGIN_MM = 6.0            # lề 4 mép (an toàn khi in)
PDF_GAP_MM = 1.0                    # khoảng cách giữa các strip (sát nhau)
# Số strip 1×N (cột đơn) mỗi trang A4 dọc — người dùng chọn 5 hoặc 6 khi xuất.
PDF_1XN_PER_PAGE_DEFAULT = 5
PDF_1XN_PER_PAGE_CHOICES = (5, 6)
# Cấu hình theo loại khung:
#  - mode "stack": strip cột đơn (1×N) XOAY NGANG 90°, xếp chồng sát nhau.
#      * 6/trang  → auto-fit (co nhỏ) để vừa 6 strip.
#      * 5/trang  → dùng KÍCH THƯỚC THẬT `strip_mm` (đúng 5×15cm), căn giữa.
#    `strip_mm` = (rộng_mm, cao_mm) của strip đứng; tỷ lệ = cao/rộng.
#  - mode "grid" : strip 2 cột (2×N) để ĐỨNG, kích thước cố định `cell_mm` (rộng, cao), shelf-pack.
PDF_LAYOUT = {
    "1×3": {"mode": "stack", "strip_mm": (50.0, 112.5)},  # placeholder (chưa có frame 1×3)
    "1×4": {"mode": "stack", "strip_mm": (50.0, 150.0)},  # 5×15cm → tỷ lệ 3.0
    "2×2": {"mode": "grid",  "cell_mm": (95.0, 141.0)},   # ~tỷ lệ 1.4825
    "2×3": {"mode": "grid",  "cell_mm": (95.0, 116.0)},   # ~tỷ lệ 1.2214
}

# ── A4 photo sheet (Ghép ảnh bo góc; ảnh góc vuông) ──────────────────────────
# Các số A4_PHOTO_* là bố cục "3×3 chuẩn" (preset có sẵn trong sheet_layout.py).
# Bố cục khác (sát nhau, 1 ảnh full, preset người dùng) do sheet_layout quản lý.
A4_PHOTO_DPI = PDF_DPI
A4_PHOTO_W_MM = 58.6
A4_PHOTO_H_MM = 88.6
A4_PHOTO_GAP_X_MM = 4.8
A4_PHOTO_GAP_Y_MM = 5.3
A4_PHOTO_MARGIN_X_MM = 12.3
A4_PHOTO_MARGIN_Y_MM = 10.3
A4_PHOTO_COLS = 3
A4_PHOTO_ROWS = 3
# Lề an toàn khi in (máy in thường không in sát mép) — dùng cho cảnh báo + preset "1 ảnh full".
A4_SAFE_MARGIN_MM = PDF_PAGE_MARGIN_MM
# Preset bố cục của người dùng: chỉ nằm trên máy này (KHÔNG đóng gói, updater không đụng tới).
A4_PRESETS_FILE = os.path.join(BASE, "a4_presets.json")
# Giới hạn cạnh dài khi giải mã ảnh nguồn để xuất A4 (ảnh full trang cần ~3500–5000 px).
A4_DECODE_HARD_MAX = 5000

# ── Ảnh đầu vào (hộp thoại chọn file, kéo thả, dán) ──────────────────────────
IMAGE_EXTS = (".jpg", ".jpeg", ".jfif", ".png", ".bmp", ".webp", ".tif", ".tiff")
IMAGE_FILE_FILTER = "Ảnh (" + " ".join("*" + e for e in IMAGE_EXTS) + ")"
# Ảnh định dạng KHÔNG hỗ trợ — gặp trong thư mục thả vào thì báo "bỏ qua" (vd HEIC của iPhone)
UNSUPPORTED_PHOTO_EXTS = (".heic", ".heif", ".avif", ".gif", ".dng", ".cr2", ".cr3", ".nef",
                          ".arw", ".raf", ".orf", ".rw2")
# Ảnh dán từ clipboard (không có file gốc) được lưu PNG vào đây để ô ảnh trỏ tới.
PASTE_DIR = os.path.join(BASE, "cache", "pasted")
