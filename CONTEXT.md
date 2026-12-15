# CONTEXT — Module lõi (non-UI) ở thư mục gốc

> Context cục bộ cho các module Python **không thuộc GUI** ở thư mục gốc:
> `constants.py`, `shapes.py`, `frame_utils.py`, `models.py`, `main.py`.
> Context tầng GUI: [ui/CONTEXT.md](ui/CONTEXT.md).
> Tổng quan: [AGENTS.md](AGENTS.md) · Cấu trúc: [ARCHITECTURE.md](ARCHITECTURE.md) ·
> Hành vi chi tiết: [SPEC.md](SPEC.md) · Quy tắc: [RULES.md](RULES.md).

## Nguyên tắc tầng (bất biến)

`constants` / `shapes` / `frame_utils` là **logic thuần**: chỉ `PyQt6` + stdlib, **KHÔNG** import
module local nào. `models` được import 3 file đó nhưng **KHÔNG** import `ui/`. Vi phạm chiều này
= tạo vòng import. Sơ đồ đầy đủ: [ARCHITECTURE.md](ARCHITECTURE.md) §"Import graph".

## Từng file

### `constants.py` — hằng số + đường dẫn
`BASE`, `FRAMES_DIR`, `OUTPUT_DIR` (tính từ `__file__` hoặc `sys.executable` khi đóng gói .exe);
`ACCENT`/`GREEN`; `ZOOM_MIN=1.0`/`ZOOM_MAX=4.0`; `SLOTS_PER_PTB=4` (chỉ là **mặc định** cho nhãn —
KHÔNG dùng để nhóm ảnh, xem SPEC §"Số ô mỗi khung là ĐỘNG"); `STRIP_ASPECT`, `OV_*` (overview).
→ Thêm hằng số toàn cục đặt ở đây.

### `shapes.py` — hình vùng fill (logic thuần)
`Shape` (base) → `_BBoxShape` → `RectShape`/`EllipseShape`; `StarShape`, `PolygonShape`.
Interface mọi shape: `bounds()`, `contains()`, `clip_path()`, `to_dict()` + editor helpers
`translate()`, `handles()`, `move_handle()`, `from_bbox()`. `Shape.from_dict()` deserialize theo
`type`. `shape_from_any()` ép tuple cũ `[x0,y0,x1,y1]` HOẶC dict → `Shape` (linh hồn tương thích ngược).
→ Thêm hình mới: subclass (bbox thì kế thừa `_BBoxShape`) + đăng ký `from_dict` + `ui/region_edit._cls_for`.

### `frame_utils.py` — xử lý ảnh (logic thuần, KHÔNG import local)
`load_image()`, `load_image_bounded()`, `detect_windows()` (dò ô trong suốt, cache `frames_cache.json` theo mtime;
`_EXPAND_FRAC=0.05`), `cover_fit()`, `compose_strip(frame, windows, slots, fmt)` (ghép ảnh + clip
theo `clip_path()` + vẽ frame lên trên), `forget_cache()`. Thuật toán + giới hạn (2×2/2×3 phải sửa
tay): [SPEC.md](SPEC.md) §"Fill region resolution".
→ Đổi logic detect/compose: xóa `frames_cache.json` để re-detect (KHÔNG xóa `frames_meta.json`).

### `models.py` — data model + cache + meta store
- **Data**: `Slot` (path/zoom/dx/dy/rotation/brightness/saturation + `copy_from`/`render_dict`), `PtbItem` (frame_path, windows[], slots[]), `render_item()`.
- **Cache ảnh khung**: `cached_frame()` / `_frame_cache`.
- **Meta store** `frames_meta.json` (TÁCH khỏi `frames_cache.json`): `resolve_regions()` (manual
  override > auto-detect), `get/set/clear_manual_regions`, `frame_display_name/set_display_name`,
  `LAYOUTS`, `layout_from_name()`, `get_layout()` (tag tay → fallback suy từ tên file),
  `set_layout()`, `guess_layout()`, `delete_frame_meta()`, `delete_frame()` (xóa file + meta + cache).
- Schema + phân loại layout: [SPEC.md](SPEC.md) §"Meta store", §"Frame layout classification".
→ Được import `constants`/`frame_utils`/`shapes`; **KHÔNG** import `ui/`.

### `main.py` — entry point
Tạo `QApplication`, `MainWindow`, chạy event loop. Không chứa logic nghiệp vụ.

## Muốn sửa … → file

| Việc | File |
|---|---|
| Hằng số, đường dẫn, token màu/zoom | `constants.py` |
| Hình vùng fill (toán/clip/hit-test) hoặc thêm hình mới | `shapes.py` |
| Dò ô tự động / ghép ảnh / cache detect | `frame_utils.py` |
| Data model, đọc/ghi `frames_meta.json`, phân loại layout, xóa khung | `models.py` |
| Làm nét AI: engine, lệnh chạy, cache, hệ số phóng khi in | `enhance.py` |
| Phiên bản app, repo cập nhật | `constants.py` (`APP_VERSION`, `UPDATE_REPO`) |
| Kiểm tra/tải/cài bản cập nhật (gộp khung, thay exe) | `updater.py` |
| Build + đóng gói zip + đăng GitHub Release | `release.py` / `release.bat` |

## Cạm bẫy cục bộ

- **Không vi phạm chiều import** (logic thuần không import local; `models` không import `ui`).
- **2 file cache tách biệt có chủ đích**: `frames_cache.json` (dò tự động, xóa được) vs
  `frames_meta.json` (dữ liệu người dùng: tên + vùng sửa tay + layout — KHÔNG xóa để "reset dò").
- **`resolve_regions` là cửa ngõ** lấy vùng — UI gọi nó, KHÔNG gọi thẳng `detect_windows`.
- **`SLOTS_PER_PTB` chỉ là mặc định** — số ô thật = `len(windows)`.
- **Đổi ảnh của ô phải qua `Slot.set_photo(path)`** (xóa bản làm nét của ảnh cũ). Vẽ/xuất
  dùng `Slot.source_path()` (bản làm nét nếu bật), KHÔNG đọc thẳng `slot.path` để vẽ.
- **`enhance.py`** không import `models`/`ui`; engine là exe ngoài ở `tools/realesrgan/`
  (ngoài git). Cache `cache/enhanced/` đặt tên theo hash(đường dẫn + mtime + size + mức).
- **`updater.py`** không import `models`/`ui`. Cài đặt chỉ THÊM khung/mục meta chưa có — không
  ghi đè dữ liệu máy người dùng. Exe đang chạy được đổi tên `.old` rồi thay; `main.py` gọi
  `cleanup_old_files()` lúc khởi động để xóa.
- **Đổi interface `Shape`** ảnh hưởng compose + canvas + meta → giữ ổn định, thêm chứ đừng phá.

## A4 3x3 Photo Sheet Data

`models.PtbItem` also supports frame-less printable sheets via `frame_path=None`
and `canvas_size=(w, h)`. `new_a4_photo_item()` builds the fixed 9-slot A4
layout from `constants.A4_PHOTO_*`; `render_item()` routes those items through
`frame_utils.compose_canvas()` instead of `compose_strip()`.

`frame_utils.compose_canvas()` shares the same cover-fit / zoom / pan slot
drawing path as `compose_strip()`, but paints onto a plain background and does
not draw a frame overlay.

For performance and memory safety, A4 rendering decodes source photos with
`load_image_bounded()` according to the print/preview slot size instead of
loading oversized source files at full resolution. Bounded decodes are cached
with a memory budget so repeated previews/edits do not re-decode large files.
`compose_canvas_scaled()` still renders A4 previews/thumbnails directly at
display size.
