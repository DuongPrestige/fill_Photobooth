# CONTEXT — `ui/` (tầng GUI)

> Context cục bộ cho thư mục `ui/`. Khi sửa/đọc code trong đây, đọc file này trước.
> Tổng quan: [../AGENTS.md](../AGENTS.md) · Cấu trúc tầng: [../ARCHITECTURE.md](../ARCHITECTURE.md) ·
> Chi tiết hành vi từng chức năng: [../SPEC.md](../SPEC.md) · Quy tắc: [../RULES.md](../RULES.md).

## Vai trò thư mục

Toàn bộ GUI PyQt6. **Được** import `models`, `constants`, `frame_utils`, `shapes`.
**KHÔNG** đặt logic xử lý ảnh thuần (→ `frame_utils.py`) hay hình học vùng fill (→ `shapes.py`)
vào đây. Mọi text hiển thị bằng tiếng Việt.

## 3 nhóm file

| Nhóm | File | Vai trò |
|---|---|---|
| **Hạ tầng dùng chung** | `helpers.py`, `region_edit.py`, `viewport_zoom.py`, `frame_gallery.py`, `pdf_export.py` | Hàm/mixin/widget/logic tái dùng |
| **Canvas** | `strip_canvas.py` (+ `RegionEditorCanvas` trong `frame_manager.py`) | Vẽ + tương tác chuột/phím |
| **Màn hình / mode** | `strip_editor.py`, `single_mode.py`, `batch_mode.py`, `frame_manager.py`, `main_window.py` | Lắp ráp UI cho từng chế độ |

## Từng file

### `helpers.py` — tiện ích UI dùng chung
`btn_style()`, `line_edit_style()`, `combo_style()` (QSS dùng chung); `info_button(cb)` (nút ℹ tròn);
`show_shortcuts_dialog(parent, sections)` (popup phím tắt theo dữ liệu); `make_checkerboard()`;
`photo_thumb()` (dùng `frame_utils.load_image_bounded()` để thumbnail ảnh lớn không vượt giới hạn Qt);
`unique_path()` (chống ghi đè khi lưu file).
→ **Luôn dùng lại các hàm này, đừng inline QSS/dialog.**

### `region_edit.py` — `RegionEditMixin` (controller sửa vùng, KHÔNG import models)
State machine `idle/creating/creating_poly/moving/resizing` + hit-test + vẽ overlay (`_paint_regions`).
Public: `start_add(type)`, `delete_selected()`. Host route event qua `_region_mouse_press/move/release`,
`_region_double_click`, `_region_key`. Host cài hook: `_regions`, `_region_frame_size`,
`_region_selected`, `_set_region_selected`, `_on_region_added/removed/mutated`.
Cũng giữ `_SHAPE_ITEMS` + `_cls_for()`.

### `viewport_zoom.py` — `ViewportZoomMixin` (zoom/pan khung nhìn, KHÔNG import models)
`_init_viewport()`, `reset_view()`, `_clamp_view_pan()`, `_widget_to_frame()`. Helper trả `bool`
(đã xử lý chưa): `_view_mouse_press/move/release`, `_view_wheel`, `_view_key_press/release`.
Chi tiết công thức zoom-vào-cursor: [../SPEC.md](../SPEC.md) §"Viewport zoom".

### `pdf_export.py` — xuất PDF A4 in màu (BatchMode, KHÔNG import widget riêng)
`plan_pages(items)` (THUẦN, test được): gom theo loại + shelf packing + căn giữa ngang/dọc →
`list[list[Placement]]` (toạ độ mm). `export_pdf(items, path, dpi=300, progress)`: `QPdfWriter`
A4 dọc, vẽ ở 300 DPI, 1×4 xoay 90° nằm ngang. Kích thước cố định theo loại ở `constants.PDF_LAYOUT`.
Chi tiết: [../SPEC.md](../SPEC.md) §"Xuất PDF A4".

### `frame_gallery.py` — `FrameThumb`, `FrameGallery`
Grid thumbnail khung. `FrameGallery(multi=…)`, state `selected`/`_thumbs`/`_active_layout`,
signal `selectionChanged`. **Hiệu năng (BẮT BUỘC giữ):** `_ICON_CACHE` (giải mã PNG 1 lần) +
`reload()` kiểu DIFF (`_drop_thumbs`, KHÔNG clear-all). Chip lọc layout: `_set_layout_filter`,
`_apply_filter`, `refresh_layout_tags`. Viền chọn đỏ `#ff1f1f` ở `FrameThumb._apply_style`.
Lý do hiệu năng: [../SPEC.md](../SPEC.md) §"Hiệu năng gallery".
`cols` cấu hình số thumbnail mỗi dòng; mặc định 4, BatchMode setup dùng 8 để panel chọn khung rộng hơn.

### `strip_canvas.py` — `StripCanvas(ViewportZoomMixin, RegionEditMixin, QLabel)`
Canvas ghép ảnh. 2 chế độ qua `set_region_mode(bool)`: photo (chọn ô/kéo/zoom ảnh) ↔ region (sửa vùng).
`load_item/clear/select_slot/reload_slot_image`, `set_bg` (PHẢI `_render()`), `clamp_slot(idx)`,
signal `slotSelected`. **Bất biến:** `item.windows` ↔ `item.slots` ↔ `_slot_imgs` phải song song —
thêm/xóa vùng qua hook `_on_region_added/removed` (auto-save bằng `set_manual_regions`).

### `strip_editor.py` — `StripEditor` (DÙNG CHUNG cho Single + Batch)
Bọc `StripCanvas` + toolbar. Toggle "Sửa ảnh / Sửa vùng" (`_set_mode` → `canvas.set_region_mode`),
ẩn/hiện `photo_bar` (zoom slider, đổi ảnh, reset) ↔ `region_bar` (combo hình, thêm/xóa vùng).
Swatch nền + nút ℹ (`_show_shortcuts`). **Thêm control ở đây → tự có ở cả 2 mode.**

### `single_mode.py` — `SingleMode` (ghép 1 PTB)
Trái: `FrameGallery`. Phải: `StripEditor`. `_on_frame` tạo `PtbItem(path, windows, len(windows))`
+ đổi nhãn nút "Tải N ảnh" theo số ô. `_load_photos` (n = `len(slots)`), `_export`
(dùng `unique_path` + nhớ `_last_export_dir`), `_delete_frame` (`models.delete_frame` + `framesChanged`).

### `batch_mode.py` — `BatchMode` (+ `PhotoDelegate/PhotoGrid/OverviewTile/OverviewHolder`)
3 trang qua `QStackedWidget`: setup → overview → editor. `_generate` tiêu thụ ảnh theo **số ô thật
của từng khung** (xoay vòng); ước lượng PTB qua `_plan_ptbs`/`_selected_frame_slots`. Export
`_export_all` (PNG/JPG, đánh số nối tiếp qua `_next_ptb_index`). **`_export_pdf`** (nút 🖨 Xuất
PDF A4) → `pdf_export.export_pdf` (1 file PDF A4 in màu). Xóa PTB = bỏ khỏi `self.items` (KHÔNG xóa
file). Chi tiết số ô động: [../SPEC.md](../SPEC.md) §"Số ô mỗi khung là ĐỘNG".

### `frame_manager.py` — `FrameManager` + `RegionEditorCanvas`
`RegionEditorCanvas(ViewportZoomMixin, RegionEditMixin, QLabel)`: sửa vùng + viewport zoom; `shapes`
phẳng; lưu tay bằng nút (`_on_region_mutated` chỉ emit). `FrameManager`: CRUD khung, combo "Loại khung"
+ "🔍 Tự đoán", swatch nền, nút ℹ. Signals: `framesChanged` (add/del → reload 3 gallery),
`layoutChanged` (đổi tag → chỉ `refresh_layout_tags`).

### `main_window.py` — `MainWindow`
Switch 3 mode (`_mode_btns` + `QStackedWidget`). Fan-out: `framesChanged → _reload_all_galleries`
(reload cả 3 gallery), `layoutChanged → _refresh_layout_filters`. Theme dark ở `_apply_theme`.
Nút `vX · Kiểm tra cập nhật` góc phải; 3 s sau khi mở tự kiểm tra ngầm (`CheckThread`),
có bản mới thì đổi nút sang xanh và mở `UpdateDialog`.

### `update_dialog.py` — `UpdateDialog` (kiểm tra / tải / cài cập nhật)
`CheckThread` + `InstallThread` (QThread) gọi `updater.py`; hộp thoại hiện ghi chú phát hành,
tiến độ tải, Hủy; cài xong `updater.restart()` rồi `QApplication.quit()`. Chạy từ mã nguồn thì
nút "Cập nhật ngay" bị tắt (dùng git pull).

### `enhance_runner.py` — `EnhanceQueue` (chạy làm nét AI nền)
Hàng đợi QProcess gọi engine Real-ESRGAN lần lượt, đọc % từ output, gán `slot.enhanced_path`.
Logic ảnh/lệnh/cache ở `enhance.py` (gốc). Không đụng widget.

### `enhance_panel.py` — `EnhancePanel` (mục "LÀM NÉT (AI)" trên thanh bên phải)
Trạng thái độ nét, mức Nhẹ/Mạnh, làm nét ô này / cả trang, tiến trình + Hủy, dùng bản làm nét,
so sánh chia đôi (`StripCanvas.set_compare`), xóa cache. StripEditor gọi `on_item_loaded()` /
`on_slot_selected()` / `refresh()`.

## Muốn sửa … → file

| Việc | File |
|---|---|
| QSS nút/combo/input | `helpers.py` |
| Logic sửa vùng (thêm/di chuyển/resize) | `region_edit.py` |
| Zoom/pan khung nhìn | `viewport_zoom.py` |
| Thumbnail / lọc gallery / hiệu năng | `frame_gallery.py` |
| Tương tác canvas khi ghép (kéo ảnh, zoom ảnh) | `strip_canvas.py` |
| Toolbar editor (slider, nút) — áp dụng cả 2 mode | `strip_editor.py` |
| Luồng ghép 1 PTB / export đơn | `single_mode.py` |
| Luồng ghép hàng loạt / export PNG-JPG | `batch_mode.py` |
| Xuất PDF A4 in màu (bố cục, kích thước, DPI) | `pdf_export.py` (+ `constants.PDF_*`) |
| CRUD khung / phân loại / sửa vùng khung | `frame_manager.py` |
| Thêm mode mới / nối signal | `main_window.py` |
| Giao diện kiểm tra/cài cập nhật | `update_dialog.py` (logic ở `updater.py` gốc) |

## Cạm bẫy cục bộ (đọc kỹ trước khi sửa)

- **`windows ↔ slots ↔ _slot_imgs` song song** trong `StripCanvas` — chỉ thêm/bớt qua hook.
- **`set_bg()` BẮT BUỘC gọi `_render()`** (pixmap cỡ-widget che stylesheet).
- **`FrameGallery.reload()` phải DIFF** — KHÔNG `_thumbs.clear()` rồi dựng lại (gây đơ ~12s).
- **`PhotoGrid` (batch) phải để thanh cuộn dọc AlwaysOn + ngang AlwaysOff** — nếu để Auto,
  thêm nhiều ảnh (tràn trang) sẽ gây vòng lặp scrollbar hiện/ẩn → relayout → GIẬT loạn xạ.
  `relayout()` có guard `_cell` để bỏ layout dư thừa. `photo_thumb` giải mã ở kích thước thu nhỏ
  (`QImageReader.setScaledSize`) cho nhanh + tự xoay EXIF.
- **Số ô mỗi khung là ĐỘNG** (3/4/6) — không hardcode 4 khi nhóm ảnh/tạo slot.
- **Export chống ghi đè** — single `unique_path`, batch `_next_ptb_index`.
- **Mixin order**: `class C(ViewportZoomMixin, RegionEditMixin, QLabel)`; gọi `_init_viewport()`
  + `_init_region_edit()` trong `__init__`.

## A4 3x3 Photo Sheet Mode

- `batch_widgets.py`: shared ordered thumbnail picker (`PhotoGrid`), overview
  tile/grid widgets, and `next_numbered_index()` export helper used by batch-like
  modes.
- `a4_photo_mode.py`: "Ghép ảnh bo góc" mode. It does not use frame gallery;
  it creates white A4 sheets with 9 fixed square-corner photo slots and reuses
  `StripEditor(allow_region_edit=False)` for photo-only crop adjustment.
- To change the A4 geometry, edit `constants.A4_PHOTO_*` and keep the sum equal
  to A4 portrait (`210 x 297mm`) unless the print spec intentionally changes.

## Photo Rotation Controls

`StripEditor` exposes rotate-left/right 90-degree buttons and a free-angle
spinbox in photo mode. Rotation is stored per `Slot` and rendered by the shared
`frame_utils` slot drawing path, so SingleMode, BatchMode, and A4 mode all export
the same rotated result shown in preview.

Các công cụ ảnh nằm ở **thanh bên phải** (`photo_bar`): Khung hình (zoom/xoay/góc),
Màu sắc (độ sáng, độ bão hòa sinh từ `_ADJUSTMENTS`, nút "☀ Áp dụng màu cho cả tờ"),
Ảnh (đổi/reset). Xử lý màu nằm ở `frame_utils.adjust_photo` — KHÔNG chỉnh màu ảnh
trong code UI. Phím tắt xoay Q/E (±90°), Shift+Q/E (±1°). A4 mode bật `focus_on_click`: chuột phải vào ô →
phóng to riêng ô đó (`StripCanvas.set_focus/_render_focus`), Esc/←/→. Nút xoay dùng ký tự ↺ ↻ (font Windows không có ⟲ ⟳ → hiện thành ":").

For A4 performance, overview thumbnails use `models.render_item_scaled()` and
`StripCanvas` composes frame-less A4 previews at the current display size instead
of full 300-DPI A4. Do not replace these paths with full `render_item()` in UI
preview code. A4 source photos are decoded with bounded dimensions in
`models`/`frame_utils` for both preview and export, so very large PNG/JPG files
do not exceed Qt image allocation limits. `StripCanvas` uses a smaller bounded
decode for frame-less A4 editor previews to keep interactions responsive.

## BatchMode Frame Replacement

Trong editor của "Ghép nhiều PTB", nút "Đổi khung" chỉ thay frame cho PTB
đang sửa. Luồng này dùng lại `FrameGallery(multi=False, cols=8)`, lấy vùng bằng
`resolve_regions()`, tạo `PtbItem` mới, rồi copy ảnh + mọi chỉnh sửa (`Slot.copy_from`) theo thứ tự
slot. Nếu khung mới ít ô hơn và các slot dư đang có ảnh, phải hỏi xác nhận;
ảnh bị rơi chỉ bị bỏ khỏi PTB hiện tại, không xóa file ảnh gốc.
