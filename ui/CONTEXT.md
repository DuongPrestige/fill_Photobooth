# CONTEXT — `ui/` (tầng GUI)

> Context cục bộ cho thư mục `ui/`. Khi sửa/đọc code trong đây, đọc file này trước.
> Tổng quan: [../AGENTS.md](../AGENTS.md) · Cấu trúc tầng: [../ARCHITECTURE.md](../ARCHITECTURE.md) ·
> Chi tiết hành vi từng chức năng: [../SPEC.md](../SPEC.md) · Quy tắc: [../RULES.md](../RULES.md).

## Vai trò thư mục

Toàn bộ GUI PyQt6. **Được** import `models`, `constants`, `frame_utils`, `shapes`, `sheet_layout`.
**KHÔNG** đặt logic xử lý ảnh thuần (→ `frame_utils.py`) hay hình học vùng fill (→ `shapes.py`)
vào đây. Mọi text hiển thị bằng tiếng Việt.

## 3 nhóm file

| Nhóm | File | Vai trò |
|---|---|---|
| **Hạ tầng dùng chung** | `helpers.py`, `region_edit.py`, `viewport_zoom.py`, `frame_gallery.py`, `pdf_export.py`, `file_drop.py`, `batch_widgets.py` | Hàm/mixin/widget/logic tái dùng |
| **Canvas** | `strip_canvas.py` (+ `RegionEditorCanvas` trong `frame_manager.py`) | Vẽ + tương tác chuột/phím |
| **Màn hình / mode** | `strip_editor.py`, `single_mode.py`, `batch_mode.py`, `a4_photo_mode.py`, `a4_layout_dialog.py`, `frame_manager.py`, `main_window.py` | Lắp ráp UI cho từng chế độ |

## Từng file

### `helpers.py` — tiện ích UI dùng chung
`btn_style()`, `line_edit_style()`, `combo_style()` (QSS dùng chung); `info_button(cb)` (nút ℹ tròn);
`show_shortcuts_dialog(parent, sections)` (popup phím tắt theo dữ liệu); `make_checkerboard()`;
`photo_thumb()` (dùng `frame_utils.load_image_bounded()` để thumbnail ảnh lớn không vượt giới hạn Qt);
`unique_path()` (chống ghi đè khi lưu file — re-export từ `frame_utils`);
`ask_choice(parent, title, text, [nút…])` (hỏi nhiều lựa chọn, nút tiếng Việt, nút cuối = Hủy/Esc, trả
chỉ số hoặc -1); `ask_text(...)` (nhập 1 dòng).
→ **Luôn dùng lại các hàm này, đừng inline QSS/dialog.**

### `file_drop.py` — nhận ảnh từ ngoài (kéo thả + dán)
`install_image_drop(widgets, cb)` (bộ lọc sự kiện, gọi `cb(paths, n_bỏ_qua)` SAU khi thả),
`paths_from_mime`, `mime_has_local_files` (kiểm tra nhanh lúc kéo), `paths_from_clipboard()`
(file đã copy / đường dẫn chữ / ảnh → PNG `cache/pasted/`), `running_as_admin()`, `skipped_text(n)`
(câu báo file bị bỏ qua — dùng chung editor / A4 / Single).

### `batch_widgets.py` — widget dùng chung Batch + A4
`PhotoDelegate` (thumbnail vừa khít ô VUÔNG, giữ tỉ lệ, căn giữa + viền/huy hiệu bám khung ảnh —
dùng chung 2 lưới dưới), `fit_icon_grid(view, cols)` (chia bề ngang thành `cols` ô vuông — dùng chung),
`THUMB_PX` (cạnh thumbnail ảnh nhập = 300), `PhotoGrid` (lưới thumbnail chọn theo thứ tự, 8 cột),
**`PhotoPool`** (kho ảnh nhập: nút Thêm/Dán/Chọn/Xóa + `PhotoGrid` + kéo thả + Ctrl+V; `photos` song song
hàng lưới; signal `changed`), **`PhotoTray`** (dải ảnh kéo vào ô: LUÔN `COLS`(4) ảnh / hàng, ô vuông = bề
rộng / 4; `fit_width()` = bề rộng mặc định (ô = chiều cao / `FIT_ROWS`(8)), phát `fitWidthChanged` (hoãn
`singleShot(0)`) khi chiều cao đổi; tối thiểu `MIN_WIDTH`; huy hiệu số lần dùng, `photoActivated`; kéo =
CHỈ sao chép qua `setSupportedDragActions(CopyAction)`), `OverviewTile` (`enable_file_drop` → `filesDropped(index, paths,
rejected)`), `OverviewHolder` (`add_tile`/`clear_tiles`/`resize_tiles`), **`export_numbered(parent, items,
folder, prefix, fmt, label)`** (xuất `<prefix>_<N>` nối tiếp số + tiến trình — Batch và A4 dùng chung),
`next_numbered_index`. `PhotoPool.add_paths(paths, rejected, quiet)` — `quiet` = không hộp cảnh báo.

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

### `pdf_export.py` — xuất PDF A4 in màu (BatchMode + `open_a4_pdf` dùng chung A4PhotoMode)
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
`swap_slot_images(a, b)`, signal `slotSelected`. Kéo thả ảnh vào ô (`accept_photo_drops`, ô đích tô
xanh → `photosDropped(ô, paths, rejected)`), Alt+kéo đổi chỗ (`slotSwapRequested`; trạng thái đổi chỗ
bị hủy khi nhả chuột ngoài cửa sổ / nạp tờ khác / sang chế độ sửa vùng), double-click ô
(`slotActivated`), `slotEdited(ô)` sau khi kéo/zoom ảnh bằng chuột. `paint_slot_outlines()` (hàm module) dùng chung với ô xem trước A4 + hộp thoại. **Bất biến:** `item.windows` ↔ `item.slots` ↔ `_slot_imgs` phải song song —
thêm/xóa vùng qua hook `_on_region_added/removed` (auto-save bằng `set_manual_regions`).

### `strip_editor.py` — `StripEditor` (DÙNG CHUNG cho Single + Batch + A4)
Bọc `StripCanvas` + toolbar. Toggle "Sửa ảnh / Sửa vùng" (`_set_mode` → `canvas.set_region_mode`),
ẩn/hiện `photo_bar` (zoom slider, đổi ảnh, reset) ↔ `region_bar` (combo hình, thêm/xóa vùng).
Swatch nền + nút ℹ (`_show_shortcuts`) + dòng thông báo `show_notice()`. **`place_photos(paths, start,
rejected)`** (tự bỏ file không đọc được — `models.is_readable_image` — và báo chung với `rejected`)
là đường DUY NHẤT đặt ảnh vào ô (thả / Ctrl+V / "Đổi ảnh ô này" / double-click ô trống / dải ảnh);
signals `photosChanged`, `photosPlaced(paths)` (ảnh vừa đặt từ ngoài — không phát khi đổi chỗ),
`leftoverPhotos`, `slotEdited` (zoom/kéo/xoay/đặt lại khung cắt). **Thêm control ở đây → tự có ở mọi mode.**

### `single_mode.py` — `SingleMode` (ghép 1 PTB)
Trái: `FrameGallery`. Phải: `StripEditor`. `_on_frame` tạo `PtbItem(path, windows, len(windows))`
+ đổi nhãn nút "Tải N ảnh" theo số ô. `_load_photos` (n = `len(slots)`), `_export`
(dùng `unique_path` + nhớ `_last_export_dir`), `_delete_frame` (`models.delete_frame` + `framesChanged`).

### `batch_mode.py` — `BatchMode`
3 trang qua `QStackedWidget`: setup (khung + `PhotoPool`; `self.photos`/`self.photo_list` là alias
của pool) → overview (`OverviewHolder`) → editor. `_generate` tiêu thụ ảnh theo **số ô thật
của từng khung** (xoay vòng); ước lượng PTB qua `_plan_ptbs`/`_selected_frame_slots`. Export
`_export_all` (PNG/JPG qua `export_numbered(..., "PTB", ...)`, đánh số nối tiếp). **`_export_pdf`** (nút 🖨 Xuất
PDF A4) → `pdf_export.export_pdf` (1 file PDF A4 in màu). Xóa PTB = bỏ khỏi `self.items` (KHÔNG xóa
file). Chi tiết số ô động: [../SPEC.md](../SPEC.md) §"Số ô mỗi khung là ĐỘNG".

### `a4_photo_mode.py` — `A4PhotoMode` ("Ghép ảnh bo góc")
3 trang: nhập ảnh (`PhotoPool` + `SheetSpecCombo` + tờ trắng + tạo) → tổng quan (ô xem trước nhận
thả ảnh, đổi bố cục + hoàn tác, xuất PNG/JPG/PDF bỏ tờ trống) → sửa 1 tờ (`PhotoTray` +
`StripEditor(allow_region_edit=False, focus_on_click=True)` trong `QSplitter`; `_fit_tray_width` giữ dải
ở `PhotoTray.fit_width()` theo chiều cao (≤ 40% bề ngang) tới khi người dùng kéo tay cầm (`splitterMoved` →
`_tray_user_sized`, rồi giữ bề rộng đó trong phiên); nhãn `tray_caption` "Ảnh đã nhập (n)"). Đổi bố cục qua
`models.apply_sheet_spec` (`snapshot_items(items, idxs)` trước để hoàn tác; `_apply_layout` trả False
khi người dùng hủy → không lưu bố cục mặc định). Undo bị xóa khi đặt/xóa ảnh, thêm/xóa tờ và khi
`editor.slotEdited`. `_after_items_changed`: nạp lại / rời editor TRƯỚC rồi mới `_populate_overview`.
`_remember_photos` (nối `editor.photosPlaced` + thả lên tờ) thêm ảnh đưa vào từ ngoài vào danh sách
ảnh, im lặng. Tạo tờ bằng `models.make_sheets`; xuất PNG/JPG bằng `export_numbered(..., "A4", ...)`.
Sau khi đóng hộp thoại bố cục (kể cả Hủy) dựng lại mọi `SheetSpecCombo` (preset có thể vừa đổi).

### `a4_layout_dialog.py` — `A4LayoutDialog` + `SheetSpecCombo`
Form hàng/cột/rộng/cao/khe/lề (`_MmSpin`: locale C, nhận `,`), xem trước bằng BẢN SAO ô của tờ mẫu
(`retarget_sheet` trên bản sao — Hủy không đổi tờ thật), lỗi/cảnh báo từ `sheet_layout.validate_spec`,
lưu/đổi tên/xóa preset, phạm vi (`scopes` do mode truyền vào: key `("one", i)` / `("all",)` /
`("group", signature)` / `None` = chỉ tờ mới). `SheetSpecCombo` (phát `specChosen`) dùng ở mode.
`keyPressEvent`: Enter chỉ xác nhận ô số / bấm nút đang focus — KHÔNG đóng hộp thoại (không
`setDefault`). `current_spec()` chỉ trả preset khi preset đó vẫn còn và cùng hình học (`_matching_preset`).
`chk_default` nhớ lựa chọn người dùng khi đi qua phạm vi "chỉ tờ mới" (luôn bật ở đó).

### `frame_manager.py` — `FrameManager` + `RegionEditorCanvas`
`RegionEditorCanvas(ViewportZoomMixin, RegionEditMixin, QLabel)`: sửa vùng + viewport zoom; `shapes`
phẳng; lưu tay bằng nút (`_on_region_mutated` chỉ emit). `FrameManager`: CRUD khung, combo "Loại khung"
+ "🔍 Tự đoán", swatch nền, nút ℹ. Signals: `framesChanged` (add/del → reload 3 gallery),
`layoutChanged` (đổi tag → chỉ `refresh_layout_tags`).

### `main_window.py` — `MainWindow`
Switch 4 mode (`_mode_btns` + `QStackedWidget`; nút i ↔ trang i). Mở app vào `a4_photo_mode`
(`_set_mode(pages.indexOf(...))`); cửa sổ phóng to ở `main.py`. Fan-out: `framesChanged → _reload_all_galleries`
(reload cả 3 gallery), `layoutChanged → _refresh_layout_filters`. Theme dark ở `_apply_theme`.
Nút `vX · Kiểm tra cập nhật` góc phải; 3 s sau khi mở tự kiểm tra ngầm (`CheckThread`),
có bản mới thì đổi nút sang xanh và mở `UpdateDialog`.
Lúc mở app báo 1 lần nếu `frames_meta.json` hỏng / bị khóa (`models.take_meta_error`).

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
| Kho ảnh nhập / dải ảnh / ô xem trước tổng quan | `batch_widgets.py` |
| Kéo thả / dán ảnh từ ngoài | `file_drop.py` |
| Luồng Ghép ảnh bo góc (A4) | `a4_photo_mode.py` |
| Form kích thước ảnh A4 + preset | `a4_layout_dialog.py` (logic ở `sheet_layout.py`) |
| Xuất PDF A4 in màu (bố cục, kích thước, DPI) | `pdf_export.py` (+ `constants.PDF_*`) |
| CRUD khung / phân loại / sửa vùng khung | `frame_manager.py` |
| Thêm mode mới / nối signal | `main_window.py` |
| Giao diện kiểm tra/cài cập nhật | `update_dialog.py` (logic ở `updater.py` gốc) |

## Cạm bẫy cục bộ (đọc kỹ trước khi sửa)

- **`windows ↔ slots ↔ _slot_imgs` song song** trong `StripCanvas` — chỉ thêm/bớt qua hook.
- **`set_bg()` BẮT BUỘC gọi `_render()`** (pixmap cỡ-widget che stylesheet).
- **`FrameGallery.reload()` phải DIFF** — KHÔNG `_thumbs.clear()` rồi dựng lại (gây đơ ~12s).
- **`PhotoGrid` (batch) phải để thanh cuộn dọc AlwaysOn + ngang AlwaysOff** — nếu để Auto,
  thêm nhiều ảnh (tràn trang) sẽ gây vòng lặp scrollbar hiện/ẩn → relayout → GIẬT loạn xạ (cả
  `PhotoTray`). `fit_icon_grid` chỉ đặt lại grid/icon khi cỡ ô đổi. `photo_thumb` giải mã ở kích thước
  thu nhỏ (`QImageReader.setScaledSize`) cho nhanh + tự xoay EXIF.
- **Lưới thumbnail `setUniformItemSizes(True)`** lấy cỡ ô từ ảnh ĐẦU TIÊN → ảnh dọc/ngang lẫn lộn bị cắt
  hoặc tràn ô. `PhotoDelegate.sizeHint` vì vậy trả ô vuông theo iconSize và tự vẽ ảnh vừa khít.
- **PyQt: `opt.icon` (và các trường struct khác) là THAM CHIẾU** — `icon = opt.icon; opt.icon = QIcon()`
  làm `icon` rỗng theo; phải sao chép `QIcon(opt.icon)` trước.
- **QLabel word-wrap trong `QSplitter`**: sizeHint ~440px làm splitter mở cột quá rộng → đặt
  `QSizePolicy.Ignored` ngang cho nhãn để widget chính (vd `PhotoTray.sizeHint`) quyết định bề rộng.
- **Lưới icon QListView xuống dòng khi mép ô CHẠM mép phải**: `cols × ô == bề rộng` → mất 1 cột (vd
  8 cột thành 7 khi bề rộng chia hết cho 8) → `fit_icon_grid` chia `(bề rộng − 1)`.
- **Icon KHÔNG phóng to quá ảnh nguồn** (`QIcon.actualSize`) → thumbnail (`THUMB_PX`) phải ≥ ô lớn nhất,
  không thì ảnh nhỏ giữa ô to.
- **Đừng đổi cỡ splitter / widget ngay trong `resizeEvent`** của QListView (resize lồng nhau → Qt bỏ lần
  resize kế của viewport, lưới giữ cỡ ô cũ; `splitterMoved` phát SAU khi đổi cỡ) → hoãn `QTimer.singleShot(0)`.
- **Số ô mỗi khung là ĐỘNG** (3/4/6) — không hardcode 4 khi nhóm ảnh/tạo slot.
- **Export chống ghi đè** — single `unique_path`, batch + A4 `export_numbered` (`next_numbered_index`).
- **`QListWidget` kéo ra ngoài**: PHẢI `setSupportedDragActions(CopyAction)` — override Python
  `supportedDragActions()` bị Qt bỏ qua; không có → kéo sang Explorer có thể Move = xóa dòng khỏi list.
- **Kéo thả trên Windows**: trả `CopyAction` (không `acceptProposedAction` — Shift+kéo đề xuất Move);
  xử lý sau khi thả bằng `QTimer.singleShot(0)` (không mở hộp thoại trong sự kiện thả); dùng
  `event.position()` (PyQt6 không có `pos()`). App chạy Administrator không nhận thả từ Explorer.
- **Bộ lọc thả file KHÔNG gắn lên `PhotoTray`** — kéo từ dải ảnh cũng mang URL file, sẽ bị nhận nhầm
  thành "thêm ảnh" vào chính danh sách.
- **Mixin order**: `class C(ViewportZoomMixin, RegionEditMixin, QLabel)`; gọi `_init_viewport()`
  + `_init_region_edit()` trong `__init__`.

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
