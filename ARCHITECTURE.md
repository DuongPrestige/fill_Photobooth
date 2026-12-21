# Architecture — Fill Photobooth

> Cấu trúc tầng & ràng buộc import. Tài liệu liên quan:
> [SPEC.md](SPEC.md) (cách hoạt động chi tiết từng chức năng) ·
> [RULES.md](RULES.md) (quy tắc bắt buộc + hướng dẫn phát triển) ·
> [AGENTS.md](AGENTS.md) (tổng quan — source of truth).

## Layer separation (bất biến — không được vi phạm)

```
frame_utils.py          Pure logic ảnh, KHÔNG import bất kỳ thứ gì từ app
shapes.py               Pure logic hình vùng fill, KHÔNG import local (chỉ PyQt6 + math)
constants.py            Hằng số + đường dẫn, không import local nào
sheet_layout.py         Bố cục tờ A4 (SheetSpec mm → ô px) + kho preset — import constants, shapes, frame_utils; KHÔNG import models/ui
models.py               Data model + cache + meta store — import constants, frame_utils, shapes, sheet_layout
enhance.py              Làm nét AI (logic thuần: engine/lệnh/cache/ảnh vào-ra) — import constants, frame_utils; KHÔNG import ui
updater.py              Kiểm tra/tải/cài bản cập nhật từ GitHub Releases (logic thuần) — import constants, KHÔNG import ui
release.py              Script dev (không nằm trong exe): build exe + đóng gói zip + đăng GitHub Release
ui/                     Toàn bộ GUI — import models, constants, frame_utils, shapes, sheet_layout, enhance, updater
main.py                 Entry point — import constants, ui.main_window, updater
```

## File map

```
main.py                 Entry point: tạo QApplication, MainWindow, chạy event loop
constants.py            BASE/FRAMES_DIR/OUTPUT_DIR, APP_VERSION/UPDATE_REPO/APP_EXE_NAME, ACCENT, GREEN, ZOOM_*, OV_*,
                        A4_* (khổ giấy, 3×3 chuẩn, A4_PRESETS_FILE), IMAGE_EXTS/IMAGE_FILE_FILTER,
                        UNSUPPORTED_PHOTO_EXTS (HEIC/RAW… → báo "bỏ qua"), PASTE_DIR
shapes.py               Shape → _BBoxShape → RectShape/EllipseShape; StarShape; PolygonShape; shape_from_any()
sheet_layout.py         SheetSpec (summary()/spacing_label()), DEFAULT_SPEC/BUILTIN_SPECS, spec_windows(),
                        validate_spec(), fill_page(), kho preset a4_presets.json: all_specs()/find_by_name()/
                        add_user_spec()/…/last_used_spec()/refresh() — mọi lần ghi đọc lại file trước (_mutate)
models.py               Slot, PtbItem, render_item(), cached_frame(), meta store + resolve_regions(),
                        take_meta_error() (frames_meta.json hỏng/bị khóa → báo 1 lần)
                        LAYOUTS, get_layout(), set_layout(), guess_layout()
                        Tờ A4: new_a4_photo_item(), make_sheets(), assign_paths(), overflow_slots(),
                        retarget_sheet(), apply_sheet_spec(), snapshot_items()/restore_snapshot(),
                        photo_content_size(), slot_decode_dim(), slot_print_factor()
                        Ảnh vào: collect_image_paths(), save_pasted_image(), is_image_path(),
                        is_readable_image() (đuôi hỗ trợ + đọc được header — loại file hỏng)
frame_utils.py          detect_windows(), cover_base(), clamp_transform(), compose_strip(),
                        load_image(), load_image_bounded(), image_header_size(), set_print_dpi(), forget_cache()
                        adjust_photo(), draw_slots(), unique_path(), read_json()/write_json_atomic(),
                        JsonCorrupt / JsonUnreadable (file hỏng → .bak / file bị khóa → không ghi đè)
enhance.py              engine_path()/available(), build_command(), parse_progress(), image_size(),
                        cache_path()/cached()/prune_cache()/clear_cache(),
                        prepare_input(), finalize_output()  ← Real-ESRGAN ncnn-vulkan (tools/realesrgan/)
updater.py              check_latest(), download(), install(), restart(), cleanup_old_files(), parse_version()
release.py              build_exe(), make_zip(), publish()  ← chạy bằng release.bat

ui/
  __init__.py
  helpers.py            btn_style(), line_edit_style(), combo_style(), photo_thumb(),
                        make_checkerboard(), unique_path(), info_button(), show_shortcuts_dialog(),
                        ask_choice() (hỏi nhiều nút tiếng Việt), ask_text() (nhập 1 dòng)
  file_drop.py          install_image_drop(), paths_from_mime(), paths_from_clipboard(), running_as_admin(),
                        skipped_text() (câu báo "Bỏ qua n file…" dùng chung)
                        ← nhận ảnh kéo thả từ Explorer / dán Ctrl+V (dùng chung mọi mode)
  region_edit.py        RegionEditMixin ← state machine sửa vùng dùng chung; _SHAPE_ITEMS, _cls_for
  viewport_zoom.py      ViewportZoomMixin ← zoom/pan khung nhìn dùng chung (2 canvas)
  pdf_export.py         plan_pages() + export_pdf() ← xuất batch ra PDF A4 in màu (BatchMode);
                        open_a4_pdf() dùng chung với A4PhotoMode
  frame_gallery.py      FrameThumb, FrameGallery (reload(), refresh_layout_tags(), chip filter)
  strip_canvas.py       StripCanvas  ← canvas ghép ảnh; mix ViewportZoomMixin + RegionEditMixin;
                        nhận thả ảnh vào ô, Alt+kéo đổi chỗ ô; paint_slot_outlines() dùng chung
  strip_editor.py       StripEditor   ← dùng chung; toggle "Sửa ảnh/Sửa vùng" + nút ℹ phím tắt
                        + thanh công cụ ảnh bên phải (cuộn được); place_photos() = 1 đường đặt ảnh vào ô
                        (thả / dán / Đổi ảnh / dải ảnh). Signals: photosChanged, photosPlaced(list),
                        leftoverPhotos, slotEdited (zoom/kéo/xoay/đặt lại khung cắt)
  enhance_runner.py     EnhanceQueue  ← hàng đợi làm nét AI chạy nền (QProcess), tín hiệu tiến trình, hủy
  enhance_panel.py      EnhancePanel  ← mục "LÀM NÉT (AI)" trên thanh bên phải (trạng thái, nút, tiến trình, so sánh)
  single_mode.py        SingleMode    ← ghép 1 PTB (+ nút Xóa khung)
  batch_widgets.py      PhotoDelegate (thumbnail ô vuông giữ tỉ lệ), fit_icon_grid(), PhotoGrid, PhotoPool
                        (kho ảnh nhập: thêm/dán/kéo thả/chọn thứ tự), PhotoTray (dải ảnh nhiều cột kéo vào
                        ô — chỉ CopyAction), OverviewTile, OverviewHolder,
                        export_numbered() (xuất <prefix>_<N> + tiến trình, dùng chung Batch/A4), next_numbered_index()
  batch_mode.py         BatchMode (+ Đổi khung, Xóa PTB) ← dùng PhotoPool + OverviewTile/Holder
  a4_photo_mode.py      A4PhotoMode ← "Ghép ảnh bo góc": nhập ảnh → tờ A4 theo bố cục → sửa từng tờ
                        (PhotoTray | StripEditor trong QSplitter) → xuất PNG/JPG/PDF
  a4_layout_dialog.py   A4LayoutDialog (form kích thước + xem trước + preset + phạm vi), SheetSpecCombo
  frame_manager.py      FrameManager + RegionEditorCanvas ← CRUD khung; mix ViewportZoomMixin + RegionEditMixin
                        Signals: framesChanged, layoutChanged
  update_dialog.py      CheckThread, InstallThread, UpdateDialog ← kiểm tra/tải/cài cập nhật (luồng nền)
  main_window.py        MainWindow    ← switch mode + fan-out reload/refresh gallery + nút/tự kiểm tra cập nhật
                        + báo frames_meta.json lỗi lúc mở app
```

> ⚠️ `app.py.bak` là bản code GỘP cũ (monolith trước khi tách module). KHÔNG sửa,
> KHÔNG import, KHÔNG chạy file này — chỉ giữ làm backup đối chiếu. Entry point
> duy nhất là `main.py`. Có thể xóa `app.py.bak` khi không cần nữa.

## Import graph (không được tạo vòng tròn)

```
constants ──────────────────────────────────────────── (no local imports)
frame_utils ────────────────────────────────────────── (no local imports)
shapes ─────────────────────────────────────────────── (no local imports)
models          ← constants, frame_utils, shapes, sheet_layout
sheet_layout    ← constants, shapes, frame_utils          (logic thuần, KHÔNG import models/ui)
enhance         ← constants, frame_utils                  (logic thuần, chỉ PyQt6.QtGui để đọc/ghi ảnh)
updater         ← constants                              (logic thuần, chỉ thư viện chuẩn)
ui/helpers      ← frame_utils
ui/file_drop     ← models                               (collect_image_paths, save_pasted_image)
ui/region_edit   ← shapes (controller thuần; KHÔNG import models)
ui/viewport_zoom ← (chỉ PyQt6; controller thuần, KHÔNG import models)
ui/pdf_export    ← constants, models, sheet_layout      (xuất PDF A4)
ui/frame_gallery ← constants, models, ui.helpers       ← models (cho layout filter)
ui/strip_canvas  ← constants, models, frame_utils, ui.region_edit, ui.viewport_zoom, ui.file_drop
ui/enhance_runner ← enhance, models
ui/enhance_panel ← constants, enhance, models, ui.helpers, ui.enhance_runner
ui/strip_editor  ← constants, models, ui.helpers, ui.strip_canvas, ui.region_edit, ui.enhance_panel, ui.file_drop
ui/batch_widgets ← constants, models, ui.helpers, ui.file_drop
ui/single_mode   ← constants, models, ui.helpers, ui.frame_gallery, ui.strip_editor, ui.file_drop
ui/batch_mode    ← constants, models, shapes, ui.helpers, ui.frame_gallery, ui.strip_editor, ui.pdf_export, ui.batch_widgets
ui/a4_layout_dialog ← constants, models, sheet_layout, ui.helpers, ui.strip_canvas
ui/a4_photo_mode ← constants, models, sheet_layout, ui.helpers, ui.strip_editor, ui.strip_canvas,
                   ui.batch_widgets, ui.a4_layout_dialog, ui.file_drop, ui.pdf_export
ui/frame_manager ← constants, models, frame_utils, shapes, ui.helpers, ui.frame_gallery, ui.region_edit, ui.viewport_zoom
ui/update_dialog ← constants, updater, ui.helpers
ui/main_window   ← constants, models, ui.helpers, ui.update_dialog, ui.single_mode, ui.batch_mode, ui.a4_photo_mode, ui.frame_manager
main             ← constants, ui.main_window, updater
```

## Tờ A4 không khung (Ghép ảnh bo góc)

Tờ A4 dùng lại `PtbItem`/`Slot`/`render_item`/`StripEditor`/`StripCanvas`: `frame_path=None`
+ `canvas_size` (px @300 DPI) + `sheet_spec` (bản sao `SheetSpec` của riêng tờ). Hình học
(mm → px) chỉ nằm ở `sheet_layout.py`; đặt ảnh / đổi bố cục / hoàn tác ở `models.py`; UI chỉ
gọi các hàm đó. Không có khung PNG nên không dùng FrameGallery hay sửa vùng.
