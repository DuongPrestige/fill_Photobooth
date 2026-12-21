# CONTEXT — Module lõi (non-UI) ở thư mục gốc

> Context cục bộ cho các module Python **không thuộc GUI** ở thư mục gốc:
> `constants.py`, `shapes.py`, `frame_utils.py`, `sheet_layout.py`, `models.py`, `main.py`.
> Context tầng GUI: [ui/CONTEXT.md](ui/CONTEXT.md).
> Tổng quan: [AGENTS.md](AGENTS.md) · Cấu trúc: [ARCHITECTURE.md](ARCHITECTURE.md) ·
> Hành vi chi tiết: [SPEC.md](SPEC.md) · Quy tắc: [RULES.md](RULES.md).

## Nguyên tắc tầng (bất biến)

`constants` / `shapes` / `frame_utils` là **logic thuần**: chỉ `PyQt6` + stdlib, **KHÔNG** import
module local nào. `sheet_layout` import `constants`/`shapes`/`frame_utils` (không import `models`).
`models` được import các file đó nhưng **KHÔNG** import `ui/`. Vi phạm chiều này
= tạo vòng import. Sơ đồ đầy đủ: [ARCHITECTURE.md](ARCHITECTURE.md) §"Import graph".

## Từng file

### `constants.py` — hằng số + đường dẫn
`BASE`, `FRAMES_DIR`, `OUTPUT_DIR` (tính từ `__file__` hoặc `sys.executable` khi đóng gói .exe);
`ACCENT`/`GREEN`; `ZOOM_MIN=1.0`/`ZOOM_MAX=4.0`; `SLOTS_PER_PTB=4` (chỉ là **mặc định** cho nhãn —
KHÔNG dùng để nhóm ảnh, xem SPEC §"Số ô mỗi khung là ĐỘNG"); `STRIP_ASPECT`, `OV_*` (overview);
`A4_*` (khổ A4, số đo 3×3 chuẩn, `A4_SAFE_MARGIN_MM`, `A4_PRESETS_FILE`, `A4_DECODE_HARD_MAX`);
`IMAGE_EXTS`/`IMAGE_FILE_FILTER` (định dạng ảnh nhận — dùng cho hộp chọn file + kéo thả); `PASTE_DIR`.
→ Thêm hằng số toàn cục đặt ở đây.

### `shapes.py` — hình vùng fill (logic thuần)
`Shape` (base) → `_BBoxShape` → `RectShape`/`EllipseShape`; `StarShape`, `PolygonShape`.
Interface mọi shape: `bounds()`, `contains()`, `clip_path()`, `to_dict()` + editor helpers
`translate()`, `handles()`, `move_handle()`, `from_bbox()`. `Shape.from_dict()` deserialize theo
`type`. `shape_from_any()` ép tuple cũ `[x0,y0,x1,y1]` HOẶC dict → `Shape` (linh hồn tương thích ngược).
→ Thêm hình mới: subclass (bbox thì kế thừa `_BBoxShape`) + đăng ký `from_dict` + `ui/region_edit._cls_for`.

### `frame_utils.py` — xử lý ảnh (logic thuần, KHÔNG import local)
`load_image()`, `load_image_bounded()`, `detect_windows()` (dò ô trong suốt, cache `frames_cache.json` theo mtime;
`_EXPAND_FRAC=0.05`), `cover_base()` + `clamp_transform()` (giới hạn zoom/kéo — dùng chung
canvas/models/enhance), `compose_strip(frame, windows, slots, fmt)` (ghép ảnh + clip
theo `clip_path()` + vẽ frame lên trên), `compose_canvas[_scaled]()` (tờ không khung), `forget_cache()`,
`image_header_size()` (kích thước ảnh từ header, có xoay EXIF), `set_print_dpi()`, `unique_path()`,
`read_json()` / `write_json_atomic()` (JSON an toàn: đọc bytes → nhận UTF-8 có/không BOM, UTF-16/32;
lỗi giải mã (ANSI, ghi dở) = hỏng; file hỏng → `.bak` tên chưa
dùng + `JsonCorrupt`; file bị khóa/không có quyền → `JsonUnreadable` = KHÔNG được ghi đè; ghi tạm
`.tmp` rồi `os.replace`, thử lại khi Windows đang giữ file). Thuật toán + giới hạn (2×2/2×3 phải sửa
tay): [SPEC.md](SPEC.md) §"Fill region resolution".
→ Đổi logic detect/compose: xóa `frames_cache.json` để re-detect (KHÔNG xóa `frames_meta.json`).

### `sheet_layout.py` — bố cục tờ A4 (logic thuần)
`SheetSpec` (frozen: rows/cols/cell_w_mm/cell_h_mm/gap/margin, `with_()`, `to_dict/from_dict`),
`DEFAULT_SPEC` + `BUILTIN_SPECS`, `spec_windows()` (mm → `RectShape` px, làm tròn từng mép),
`validate_spec()` (lỗi/cảnh báo tiếng Việt), `fill_page()`, `same_geometry()`, `spacing_label()` (khe/lề —
phân biệt 2 bố cục cùng `summary()`). Kho preset người dùng `a4_presets.json` (`all_specs/find_by_name/
add/update/rename/delete_user_spec`, `last_used_spec/set_last_used`, `take_load_error`, `set_store_path`
cho kiểm thử). Mọi lần ghi đi qua `_mutate`: ĐỌC LẠI file → sửa → ghi nguyên tử (2 cửa sổ app không
đè preset của nhau; file đang bị khóa → báo lỗi, không ghi).

### `models.py` — data model + cache + meta store
- **Data**: `Slot` (path/zoom/dx/dy/rotation/brightness/saturation + `copy_from`/`render_dict`/`reset_geometry`), `PtbItem` (frame_path, windows[], slots[], canvas_size, sheet_spec, `swap_slots`), `render_item()`.
- **Tờ A4**: `new_a4_photo_item(spec)`, `make_sheets(paths, spec)`, `item_spec()`, `assign_paths()`
  (đặt ảnh — dùng chung mọi mode), `overflow_slots()`, `retarget_sheet()`/`pack_slots()`/
  `apply_sheet_spec()` (đổi bố cục không mất ảnh; chỉ dồn ảnh trong từng CỤM tờ liền nhau),
  `snapshot_items(items, indices)`/`restore_snapshot()` (hoàn tác: chỉ các tờ trong phạm vi, có góc xoay,
  giới hạn lại khi khôi phục), `clamp_slot_to_window()`, `photo_content_size()` (kích thước file +
  phần ảnh thật sau khi cắt viền trong suốt) → `slot_decode_dim()`/`slot_print_factor()`.
- **Ảnh vào**: `is_readable_image()` (đuôi hỗ trợ + đọc được header → loại file 0 byte / hỏng / HEIC đổi
  đuôi .jpg — đặt vào ô sẽ in ra ô trắng), `collect_image_paths()` (lọc + sắp xếp tên tự nhiên; HEIC/RAW trong thư mục thả vào
  cũng tính là "bỏ qua" để báo người dùng), `save_pasted_image()`, `is_image_path()`.
- **Cache ảnh khung**: `cached_frame()` / `_frame_cache`.
- **Meta store** `frames_meta.json` (TÁCH khỏi `frames_cache.json`; hỏng → `.bak` + `take_meta_error()`
  cho MainWindow báo; bị khóa → không ghi đè): `resolve_regions()` (manual
  override > auto-detect), `get/set/clear_manual_regions`, `frame_display_name/set_display_name`,
  `LAYOUTS`, `layout_from_name()`, `get_layout()` (tag tay → fallback suy từ tên file),
  `set_layout()`, `guess_layout()`, `delete_frame_meta()`, `delete_frame()` (xóa file + meta + cache).
- Schema + phân loại layout: [SPEC.md](SPEC.md) §"Meta store", §"Frame layout classification".
→ Được import `constants`/`frame_utils`/`shapes`/`sheet_layout`; **KHÔNG** import `ui/`.

### `main.py` — entry point
Tạo `QApplication`, `MainWindow`, chạy event loop. Không chứa logic nghiệp vụ.

## Muốn sửa … → file

| Việc | File |
|---|---|
| Hằng số, đường dẫn, token màu/zoom | `constants.py` |
| Hình vùng fill (toán/clip/hit-test) hoặc thêm hình mới | `shapes.py` |
| Dò ô tự động / ghép ảnh / cache detect | `frame_utils.py` |
| Data model, đọc/ghi `frames_meta.json`, phân loại layout, xóa khung | `models.py` |
| Bố cục tờ A4 (mm → ô, preset có sẵn, giới hạn, kho preset) | `sheet_layout.py` |
| Đặt ảnh vào tờ / đổi bố cục tờ / hoàn tác / lọc ảnh kéo thả | `models.py` |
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
- **`a4_presets.json`** là dữ liệu riêng từng máy (gitignore, không đóng gói/cập nhật).
- **`frames_cache.json` nằm trong git** → `_save_cache` giữ định dạng cũ (1 dòng, ASCII).

## Tờ A4 không khung

`PtbItem(frame_path=None, canvas_size=(2480, 3508), sheet_spec=…)`; `render_item()` đi qua
`frame_utils.compose_canvas()` (cùng đường vẽ ô với `compose_strip`, nền trắng, không vẽ khung) và
gắn 300 DPI. Ảnh nguồn giải mã có giới hạn (`load_image_bounded` + `slot_decode_dim`, có cache theo
dung lượng); xem trước / thumbnail dùng `render_item_scaled()` → `compose_canvas_scaled()` ở kích
thước hiển thị. Chi tiết: [SPEC.md](SPEC.md) §"Ghép ảnh bo góc", §"Preview Performance".
