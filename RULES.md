# Rules & Development Guide — Fill Photobooth

> Quy tắc bắt buộc + hướng dẫn mở rộng. Tài liệu liên quan:
> [ARCHITECTURE.md](ARCHITECTURE.md) (cấu trúc tầng) ·
> [SPEC.md](SPEC.md) (cách hoạt động chi tiết) ·
> [AGENTS.md](AGENTS.md) (tổng quan — source of truth).

## Project Rules

### Quy tắc SỐ 1 — Tái sử dụng tối đa (BẮT BUỘC, ưu tiên cao nhất)

Trước khi viết BẤT KỲ code mới nào (sửa lỗi hoặc thêm chức năng):

1. **Phải kiểm tra code hiện có trước.** Tìm hàm/lớp/mixin đã có làm việc tương tự
   (xem nhanh: `ui/helpers.py`, `ui/region_edit.py`, `ui/viewport_zoom.py`, `models.py`,
   `frame_utils.py`, `shapes.py`, mục "Tái sử dụng code" trong [SPEC.md](SPEC.md)).
   KHÔNG viết lại thứ đã có.
2. **Phải dùng hàm/lớp có sẵn** thay vì copy-paste hay inline lại logic. Ví dụ điển hình:
   QSS dùng `btn_style/line_edit_style/combo_style`; nút ℹ dùng `info_button`; popup phím tắt
   dùng `show_shortcuts_dialog`; lưu file dùng `unique_path`; zoom/pan canvas mix `ViewportZoomMixin`;
   sửa vùng mix `RegionEditMixin`; hình bbox kế thừa `_BBoxShape`; hỏi người dùng dùng `ask_choice`;
   nhận ảnh kéo thả/dán dùng `ui/file_drop`; kho ảnh nhập dùng `PhotoPool`; đặt ảnh vào ô dùng
   `StripEditor.place_photos` / `models.assign_paths`.
3. **Khi định hướng chức năng mới**, trước tiên rà soát kiến trúc hiện tại
   ([ARCHITECTURE.md](ARCHITECTURE.md): Layer separation + Import graph) và phần
   "Tổ chức code khi phát triển thêm" bên dưới, rồi quyết định: phần nào dùng lại được,
   phần nào thật sự cần viết mới.
4. **Nếu cùng một logic xuất hiện ≥2 nơi → PHẢI tách thành hàm/lớp/mixin dùng chung** đặt ở
   file phù hợp (logic thuần ảnh → `frame_utils`; hình học vùng → `shapes`; state/persist →
   `models`; tiện ích UI → `ui/helpers`; hành vi canvas dùng chung → mixin riêng như
   `region_edit`/`viewport_zoom`). KHÔNG để code trùng lặp tồn tại.
5. **Chia file theo chức năng hợp lý để dễ tái dùng**: giữ controller thuần (mixin) KHÔNG phụ
   thuộc `models`/widget cụ thể; tuân thủ Layer separation (logic thuần không import UI).
6. Khi tách/đổi điểm dùng chung → cập nhật mục "Tái sử dụng code" ([SPEC.md](SPEC.md)) +
   File map + Import graph ([ARCHITECTURE.md](ARCHITECTURE.md)) để lần sau tìm thấy.
7. **Thêm/xóa/đổi vai trò một file** → cập nhật `CONTEXT.md` của thư mục chứa nó
   ([CONTEXT.md](CONTEXT.md) cho gốc, [ui/CONTEXT.md](ui/CONTEXT.md) cho `ui/`): mô tả file,
   bảng "muốn sửa … → file", cạm bẫy cục bộ.

> Mục tiêu: sửa một chỗ là cả hệ thống được lợi. Trùng lặp code là nợ kỹ thuật — xử lý ngay
> khi phát hiện, đừng để tích tụ.

### Khi sửa `frame_utils.py`
- Không import gì từ local project (models, constants, ui, shapes)
- Public API: `detect_windows`, `cover_base`, `clamp_transform`, `compose_strip`,
  `load_image`, `load_image_bounded`, `image_header_size`, `set_print_dpi`, `forget_cache`,
  `adjust_photo`, `unique_path`, `read_json`, `write_json_atomic`, `JsonCorrupt`, `JsonUnreadable`
- File JSON của người dùng (preset, meta): đọc bằng `read_json(..., backup_corrupt=True)`;
  gặp `JsonUnreadable` (file bị khóa) thì **KHÔNG được ghi đè** file đó cho tới khi đọc lại được
- `frames_cache.json` nằm trong git → `_save_cache` giữ đúng định dạng cũ (`indent=None`,
  `ensure_ascii=True`) để không tạo diff lớn
- Khi đổi logic detect/compose → xóa `frames_cache.json` để force re-detect
  (KHÔNG xóa `frames_meta.json` — đó là sửa tay + layout tag của người dùng)
- `_EXPAND_FRAC = 0.05` — tăng kích thước vùng auto-detect thêm 5% (2.5% mỗi phía)

### Khi sửa `shapes.py`
- Không import gì từ local project (chỉ `PyQt6.QtCore/QtGui` + `math`)
- Mỗi Shape phải implement: `bounds()`, `contains()`, `clip_path()`, `to_dict()`,
  và editor helpers `translate()`, `handles()`, `move_handle()`, `from_bbox()`
- Thêm Shape mới → đăng ký trong `Shape.from_dict()` và `RegionEditorCanvas._cls_for()`

### Khi sửa `sheet_layout.py` (bố cục tờ A4)
- Chỉ import `constants`, `shapes`, `frame_utils`; KHÔNG import `models`/`ui` (logic thuần)
- Mọi đổi mm → px của tờ A4 đi qua `spec_windows()` (làm tròn TỪNG MÉP). KHÔNG tự tính ô ở UI.
- `SheetSpec` là frozen dataclass: đổi bằng `spec.with_(...)`; preset có sẵn (`builtin`) không sửa/xóa.
- Thêm field mới cho `SheetSpec` → sửa `to_dict`/`from_dict` (giá trị lạ phải bị chặn, không crash)
  + `validate_spec` + form trong `ui/a4_layout_dialog.py`.
- `a4_presets.json` là dữ liệu RIÊNG từng máy: KHÔNG commit (đã `.gitignore`), KHÔNG đưa vào
  `release.py` / `updater.py`.
- Ghi kho preset CHỈ qua `_mutate(fn)` (đọc lại file → sửa → `write_json_atomic`) — không ghi từ bản
  cache `_store`, nếu không 2 cửa sổ app sẽ đè mất preset của nhau. Kiểm tra trùng tên trước khi lưu:
  `refresh()` rồi `find_by_name` (so theo tên ĐÃ cắt `MAX_NAME`); preset có thể đã bị xóa ở cửa sổ khác
  → `update/rename_user_spec` ném `KeyError`, UI phải bắt (lỗi không bắt trong slot PyQt6 = tắt app).

### Khi sửa `enhance.py` (làm nét AI)
- Chỉ import `constants`, `frame_utils` + PyQt6.QtGui/QtCore; KHÔNG import `models`/`ui` (logic thuần)
- Không chạy tiến trình ở đây — chạy nền + tiến độ thuộc `ui/enhance_runner.py` (QProcess)
- Engine Real-ESRGAN là exe ngoài, KHÔNG commit vào git (`tools/` bị ignore) — xem AGENTS.md
- Đổi cách xử lý ảnh ra (mức, kích thước) → nhớ đổi khóa trong `cache_path()` để không dùng nhầm cache cũ

### Khi phát hành phiên bản mới / sửa `updater.py`
- Tăng `APP_VERSION` trong `constants.py` → commit + push → chạy `release.bat` (tag `v<APP_VERSION>`).
  Không tăng version thì máy khác KHÔNG thấy bản mới (so sánh theo số version).
- Tên zip phải khớp `PhotoboothComposer*.zip`, exe trong zip tên `APP_EXE_NAME` — updater tìm theo đó.
- Cài đặt chỉ được THÊM khung/mục meta chưa có; KHÔNG ghi đè `frames_meta.json`/khung của máy người dùng.
- `a4_presets.json` không đóng gói, không cập nhật — preset của máy người dùng giữ nguyên.
- `updater.py` chỉ dùng thư viện chuẩn + `constants`; mạng/ghi file chạy ở luồng nền (`ui/update_dialog.py`).

### Khi sửa `models.py`
- Được import `constants`, `frame_utils`, `shapes`, `sheet_layout`; KHÔNG import từ `ui/`
- Đổi ảnh của ô: `Slot.set_photo(path)` (KHÔNG gán `slot.path =`); vẽ/xuất dùng `Slot.source_path()`;
  đặt nhiều ảnh vào tờ dùng `assign_paths`
- Mọi state thay đổi (`slot.zoom`, `slot.dx/dy`) phải gọi `canvas.clamp_slot()` sau đó (tờ không mở
  trong editor: `models.clamp_slot_to_window`)
- Đổi bố cục tờ A4 chỉ qua `retarget_sheet` / `apply_sheet_spec` (không mất ảnh); lưu trạng thái
  hoàn tác bằng `snapshot_items(items, indices)` TRƯỚC khi đổi (chỉ các tờ trong phạm vi). Hoàn tác chỉ
  hợp lệ khi chưa sửa gì sau đó → UI PHẢI xóa undo khi đặt/xóa ảnh, thêm/xóa tờ, hoặc chỉnh khung
  cắt (`StripEditor.slotEdited`)
- Kích thước ảnh dùng cho giới hạn / giải mã / hệ số phóng khi in lấy từ `photo_content_size`
  (phần ảnh THẬT sau khi cắt viền trong suốt) — không dùng thẳng kích thước header của file
- Tạo tờ từ danh sách ảnh: `make_sheets`; ô thừa khi bớt ô: `overflow_slots` (không tự đếm lại)
- Ảnh từ ngoài (thả / dán / chọn file) chỉ được vào ô khi `is_readable_image` (đuôi + header đọc được);
  `collect_image_paths` và `StripEditor.place_photos` đã lọc sẵn — đường mới phải đi qua 1 trong 2
- Layout tag nằm cùng entry với `display_name`/`regions` trong `frames_meta.json`

### Khi sửa `ui/`
- Logic xử lý ảnh thuộc về `frame_utils.py`, không inline vào class GUI
- Sau mọi thay đổi data model → gọi `canvas._render()` để refresh
- Dùng `btn_style(color)` thay vì viết stylesheet QPushButton inline
- UI text dùng tiếng Việt
- **Viewport zoom**: cả `StripCanvas` và `RegionEditorCanvas` đều có viewport zoom qua
  `ViewportZoomMixin` — khi thêm canvas mới tương tự hãy mix lại mixin đó, đừng viết lại.
- **Nút ℹ phím tắt + popup**: dùng `helpers.info_button(cb)` + `helpers.show_shortcuts_dialog(parent, sections)`.

### Màu sắc & design tokens

```python
ACCENT  = "#0078d4"   # blue — nút chính, chip filter active
GREEN   = "#107c41"   # green — nút export
"#ff1f1f"             # đỏ — viền khung được chọn (FrameThumb)
"#1e1e1e"             # background chính (dark theme)
"#2a2a2a"             # background chip filter inactive, combo layout
"#3a3a3a"             # background ô input, panel
"#555"                # border, nút phụ
"#ccc", "#ddd"        # text chính
"#888", "#aaa"        # text phụ, hint
```

---

## Tổ chức code khi phát triển thêm

### Thêm chức năng mới hoàn toàn (ví dụ: in ảnh, share, watermark)

1. Nếu cần logic xử lý ảnh → thêm hàm vào `frame_utils.py`
2. Nếu cần data model mới → thêm class/hàm vào `models.py`
3. Tạo file UI mới trong `ui/`, ví dụ `ui/watermark_editor.py`
4. Import vào `ui/main_window.py` hoặc mode tương ứng

### Thêm Mode mới (ví dụ: chế độ in layout 2×2)

1. Tạo file mới trong `ui/` (vd `ui/print_mode.py`, class `PrintMode`) theo pattern của `single_mode.py` (panel trái/phải) hoặc `batch_mode.py`
2. Trong `ui/main_window.py`: thêm `QPushButton` vào list `self._mode_btns`,
   thêm `self.print_mode = PrintMode()` và `self.pages.addWidget(self.print_mode)`.
   `_set_mode(idx)` đã là vòng lặp tổng quát nên không cần sửa.

### Thêm hình vùng fill mới (ví dụ: trái tim, lục giác)

1. Thêm subclass `Shape` trong `shapes.py` (implement đủ interface; hình dạng bbox thì kế thừa `_BBoxShape`)
2. Đăng ký trong `Shape.from_dict()` (deserialize theo `type`)
3. Thêm vào `_SHAPE_ITEMS` và `_cls_for()` trong `ui/region_edit.py`

### Thêm loại khung layout mới (ví dụ: 3×3)

1. Thêm vào `LAYOUTS` trong `models.py`
2. Cập nhật `guess_layout()` nếu muốn tự đoán
3. `FrameGallery` tự render chip mới (đọc từ `LAYOUTS`)

### Bổ sung tính năng vào chức năng có sẵn

| Muốn sửa | File cần chỉnh |
|---|---|
| Cách detect ô tự động trong frame | `frame_utils.py` → `_detect_windows_impl` |
| Tỷ lệ expand vùng auto-detect | `frame_utils.py` → `_EXPAND_FRAC` (hiện = 0.05) |
| Thứ tự ưu tiên manual vs auto | `models.py` → `resolve_regions` |
| Phân loại layout khung | `models.py` → `LAYOUTS`, `get/set/guess_layout` |
| Hình dạng vùng fill (math, clip, hit-test) | `shapes.py` |
| Cách render ảnh vào ô | `frame_utils.py` → `compose_strip` |
| Sửa vùng fill (UI thêm/di chuyển/resize) | `ui/region_edit.py` → `RegionEditMixin` |
| Zoom/pan khung nhìn canvas | `ui/viewport_zoom.py` → `ViewportZoomMixin` |
| CRUD khung (nhập/xóa/đổi tên/gán loại) | `ui/frame_manager.py` → `FrameManager` |
| Thêm controls vào editor (slider, button…) | `ui/strip_editor.py` |
| Thêm tương tác lên canvas (gesture, shortcut…) | `ui/strip_canvas.py` |
| Màu nền xem trước canvas | `set_bg()` (StripCanvas + RegionEditorCanvas) — PHẢI gọi `_render()` |
| Tên file xuất (chống ghi đè) | `helpers.unique_path` (single) · `batch_widgets.export_numbered` (Batch `PTB_<N>`, A4 `A4_<N>`) |
| Xuất PDF A4 in màu (bố cục/size/DPI) | `ui/pdf_export.py` + `constants.PDF_*` |
| Thêm nút vào toolbar ghép ảnh | `ui/single_mode.py` / `ui/batch_mode.py` |
| Bộ lọc gallery theo loại khung | `ui/frame_gallery.py` → `_apply_filter`, `_set_layout_filter` |
| Thêm loại frame vào gallery | `ui/frame_gallery.py` |
| Thêm hằng số toàn cục | `constants.py` |
| QSS dùng chung (button/combo/input) | `ui/helpers.py` → `btn_style/combo_style/line_edit_style` |
| Bố cục tờ A4 (preset có sẵn, giới hạn, cảnh báo) | `sheet_layout.py` → `BUILTIN_SPECS`, `validate_spec` |
| Đặt ảnh vào tờ / đổi bố cục / hoàn tác | `models.py` → `assign_paths`, `apply_sheet_spec`, `snapshot_items` |
| Form kích thước ảnh A4 + xem trước + preset | `ui/a4_layout_dialog.py` |
| Luồng Ghép ảnh bo góc (nhập/tổng quan/sửa/xuất) | `ui/a4_photo_mode.py` |
| Kéo thả / dán ảnh (định dạng, thư mục, clipboard) | `ui/file_drop.py` + `models.collect_image_paths` + `constants.IMAGE_EXTS` |
| Thả ảnh vào ô / Alt+kéo đổi chỗ | `ui/strip_canvas.py` (sự kiện) + `StripEditor.place_photos` |

### Widget / mixin tái sử dụng

- `StripEditor` được dùng ở SingleMode, BatchMode và A4PhotoMode. Thêm control vào `StripEditor` → tự động có ở mọi mode.
- `PhotoPool` (kho ảnh nhập + kéo thả/dán) dùng ở BatchMode và A4PhotoMode; `OverviewTile`/`OverviewHolder` cũng vậy.
- `export_numbered()` (xuất `<prefix>_<N>` nối tiếp số + tiến trình + Hủy) dùng chung BatchMode và A4PhotoMode.
- Lưới thumbnail ảnh (`PhotoGrid`, `PhotoTray`) dùng chung `PhotoDelegate` (ô vuông, ảnh giữ tỉ lệ) +
  `fit_icon_grid()` — lưới ảnh mới dùng lại 2 thứ này, không tự tính gridSize/iconSize.
- Kéo từ list/dải ảnh trong app: `QListWidget.setSupportedDragActions(CopyAction)` — override Python
  `supportedDragActions()` KHÔNG có tác dụng; thiếu dòng này kéo ra Explorer/app khác có thể XÓA ảnh khỏi list.
- `FrameGallery` được dùng ở cả 3 mode. Chip filter layout nằm trong `FrameGallery` → tự động có ở mọi nơi.
- `ViewportZoomMixin` + `RegionEditMixin` dùng chung cho mọi canvas; `helpers.*` dùng chung toàn UI.
