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
models.py               Data model + cache + meta store — import constants, frame_utils, shapes
enhance.py              Làm nét AI (logic thuần: engine/lệnh/cache/ảnh vào-ra) — import constants, KHÔNG import ui
updater.py              Kiểm tra/tải/cài bản cập nhật từ GitHub Releases (logic thuần) — import constants, KHÔNG import ui
release.py              Script dev (không nằm trong exe): build exe + đóng gói zip + đăng GitHub Release
ui/                     Toàn bộ GUI — import models, constants, frame_utils, shapes
main.py                 Entry point — import constants, ui.main_window, updater
```

## File map

```
main.py                 Entry point: tạo QApplication, MainWindow, chạy event loop
constants.py            BASE/FRAMES_DIR/OUTPUT_DIR, APP_VERSION/UPDATE_REPO/APP_EXE_NAME, ACCENT, GREEN, ZOOM_*, OV_*
shapes.py               Shape → _BBoxShape → RectShape/EllipseShape; StarShape; PolygonShape; shape_from_any()
models.py               Slot, PtbItem, render_item(), cached_frame(), meta store + resolve_regions()
                        LAYOUTS, get_layout(), set_layout(), guess_layout()
frame_utils.py          detect_windows(), cover_fit(), compose_strip(), load_image(), load_image_bounded(), forget_cache()
                        adjust_photo(), draw_slots()
enhance.py              engine_path()/available(), build_command(), parse_progress(), image_size(),
                        upsample_factor(), cache_path()/cached()/prune_cache()/clear_cache(),
                        prepare_input(), finalize_output()  ← Real-ESRGAN ncnn-vulkan (tools/realesrgan/)
updater.py              check_latest(), download(), install(), restart(), cleanup_old_files(), parse_version()
release.py              build_exe(), make_zip(), publish()  ← chạy bằng release.bat

ui/
  __init__.py
  helpers.py            btn_style(), line_edit_style(), combo_style(), photo_thumb(),
                        make_checkerboard(), unique_path(), info_button(), show_shortcuts_dialog()
  region_edit.py        RegionEditMixin ← state machine sửa vùng dùng chung; _SHAPE_ITEMS, _cls_for
  viewport_zoom.py      ViewportZoomMixin ← zoom/pan khung nhìn dùng chung (2 canvas)
  pdf_export.py         plan_pages() + export_pdf() ← xuất batch ra PDF A4 in màu (BatchMode)
  frame_gallery.py      FrameThumb, FrameGallery (reload(), refresh_layout_tags(), chip filter)
  strip_canvas.py       StripCanvas  ← canvas ghép ảnh; mix ViewportZoomMixin + RegionEditMixin
  strip_editor.py       StripEditor   ← dùng chung; toggle "Sửa ảnh/Sửa vùng" + nút ℹ phím tắt
                        + thanh công cụ ảnh bên phải (cuộn được)
  enhance_runner.py     EnhanceQueue  ← hàng đợi làm nét AI chạy nền (QProcess), tín hiệu tiến trình, hủy
  enhance_panel.py      EnhancePanel  ← mục "LÀM NÉT (AI)" trên thanh bên phải (trạng thái, nút, tiến trình, so sánh)
  single_mode.py        SingleMode    ← ghép 1 PTB (+ nút Xóa khung)
  batch_mode.py         BatchMode, PhotoDelegate, PhotoGrid, OverviewTile, OverviewHolder (+ Xóa PTB)
  frame_manager.py      FrameManager + RegionEditorCanvas ← CRUD khung; mix ViewportZoomMixin + RegionEditMixin
                        Signals: framesChanged, layoutChanged
  update_dialog.py      CheckThread, InstallThread, UpdateDialog ← kiểm tra/tải/cài cập nhật (luồng nền)
  main_window.py        MainWindow    ← switch mode + fan-out reload/refresh gallery + nút/tự kiểm tra cập nhật
```

> ⚠️ `app.py.bak` là bản code GỘP cũ (monolith trước khi tách module). KHÔNG sửa,
> KHÔNG import, KHÔNG chạy file này — chỉ giữ làm backup đối chiếu. Entry point
> duy nhất là `main.py`. Có thể xóa `app.py.bak` khi không cần nữa.

## Import graph (không được tạo vòng tròn)

```
constants ──────────────────────────────────────────── (no local imports)
frame_utils ────────────────────────────────────────── (no local imports)
shapes ─────────────────────────────────────────────── (no local imports)
models          ← constants, frame_utils, shapes
enhance         ← constants                              (logic thuần, chỉ PyQt6.QtGui để đọc/ghi ảnh)
updater         ← constants                              (logic thuần, chỉ thư viện chuẩn)
ui/helpers      ← (chỉ PyQt6)
ui/region_edit   ← shapes (controller thuần; KHÔNG import models)
ui/viewport_zoom ← (chỉ PyQt6; controller thuần, KHÔNG import models)
ui/pdf_export    ← constants, models                    (xuất PDF A4)
ui/frame_gallery ← constants, models, ui.helpers       ← models (cho layout filter)
ui/strip_canvas  ← constants, models, frame_utils, ui.region_edit, ui.viewport_zoom
ui/enhance_runner ← enhance, models
ui/enhance_panel ← constants, enhance, ui.helpers, ui.enhance_runner
ui/strip_editor  ← constants, models, ui.helpers, ui.strip_canvas, ui.enhance_panel
ui/single_mode   ← constants, models, ui.helpers, ui.frame_gallery, ui.strip_editor
ui/batch_mode    ← constants, models, shapes, ui.helpers, ui.frame_gallery, ui.strip_editor, ui.pdf_export
ui/frame_manager ← constants, models, frame_utils, shapes, ui.helpers, ui.frame_gallery, ui.region_edit, ui.viewport_zoom
ui/update_dialog ← constants, updater, ui.helpers
ui/main_window   ← constants, ui.helpers, ui.update_dialog, ui.single_mode, ui.batch_mode, ui.frame_manager
main             ← constants, ui.main_window, updater
```

## A4 3x3 Photo Sheet Additions

```
ui/batch_widgets.py    Shared ordered photo grid, overview tiles, numbered export helper
ui/a4_photo_mode.py    "Ghép ảnh bo góc" mode: plain white A4, 9 fixed photo slots, PNG/JPG/PDF export
```

The A4 mode reuses `PtbItem`, `Slot`, `render_item`, `StripEditor`, `StripCanvas`,
`frame_utils.cover_fit`, and shared batch widgets. A4 sheets use `PtbItem.frame_path=None`
+ `canvas_size` instead of a frame PNG, so no frame-gallery or region editing is involved.
