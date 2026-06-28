# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

**Fill Photobooth** — ứng dụng desktop PyQt6 ghép ảnh vào khung photobooth strip. Người dùng chọn frame PNG có các ô trong suốt, đưa ảnh vào từng ô, chỉnh zoom/pan, xuất PNG/JPG.

---

## Commands

```bash
# Cài thư viện lần đầu
pip install -r requirements.txt

# Chạy ứng dụng
python main.py

# Build thành .exe (cần PyInstaller)
build.bat

# Tạo 50 frame mẫu để test
python create_sample_frames.py
```

Không có test suite hay linter. Mọi thay đổi phải `python main.py` để kiểm tra thủ công.

---

## Architecture

### Layer separation (bất biến — không được vi phạm)

```
frame_utils.py          Pure logic ảnh, KHÔNG import bất kỳ thứ gì từ app
shapes.py               Pure logic hình vùng fill, KHÔNG import local (chỉ PyQt6 + math)
constants.py            Hằng số + đường dẫn, không import local nào
models.py               Data model + cache + meta store — import constants, frame_utils, shapes
ui/                     Toàn bộ GUI — import models, constants, frame_utils, shapes
main.py                 Entry point — import constants, ui.main_window
```

### File map

```
main.py                 Entry point: tạo QApplication, MainWindow, chạy event loop
constants.py            BASE/FRAMES_DIR/OUTPUT_DIR, ACCENT, GREEN, ZOOM_*, OV_*
shapes.py               Shape + RectShape/EllipseShape/StarShape/PolygonShape, shape_from_any()
models.py               Slot, PtbItem, render_item(), cached_frame(), meta store + resolve_regions()
frame_utils.py          detect_windows(), cover_fit(), compose_strip(), load_image(), forget_cache()

ui/
  __init__.py
  helpers.py            btn_style(), line_edit_style(), photo_thumb(), make_checkerboard()
  region_edit.py        RegionEditMixin ← state machine sửa vùng dùng chung; _SHAPE_ITEMS, _cls_for
  frame_gallery.py      FrameThumb, FrameGallery (có reload())
  strip_canvas.py       StripCanvas  ← canvas ghép ảnh; mix RegionEditMixin (toggle sửa vùng)
  strip_editor.py       StripEditor   ← dùng chung; toggle "Sửa ảnh/Sửa vùng" + region toolbar
  single_mode.py        SingleMode    ← ghép 1 PTB (+ nút Xóa khung)
  batch_mode.py         BatchMode, PhotoDelegate, PhotoGrid, OverviewTile, OverviewHolder (+ Xóa PTB)
  frame_manager.py      FrameManager, RegionEditorCanvas ← quản lý khung (CRUD) + sửa vùng fill
  main_window.py        MainWindow    ← switch 3 mode + fan-out reload gallery
```

> ⚠️ `app.py.bak` là bản code GỘP cũ (monolith trước khi tách module). KHÔNG sửa,
> KHÔNG import, KHÔNG chạy file này — chỉ giữ làm backup đối chiếu. Entry point
> duy nhất là `main.py`. Có thể xóa `app.py.bak` khi không cần nữa.

### Import graph (không được tạo vòng tròn)

```
constants ──────────────────────────────────────────── (no local imports)
frame_utils ────────────────────────────────────────── (no local imports)
shapes ─────────────────────────────────────────────── (no local imports)
models          ← constants, frame_utils, shapes
ui/helpers      ← (chỉ PyQt6)
ui/region_edit   ← shapes (controller thuần; KHÔNG import models)
ui/frame_gallery ← constants, ui.helpers
ui/strip_canvas  ← constants, models, frame_utils, ui.region_edit
ui/strip_editor  ← constants, models, ui.helpers, ui.strip_canvas, ui.region_edit
ui/single_mode   ← constants, models, ui.helpers, ui.frame_gallery, ui.strip_editor
ui/batch_mode    ← constants, models, shapes, ui.helpers, ui.frame_gallery, ui.strip_editor
ui/frame_manager ← constants, models, frame_utils, shapes, ui.helpers, ui.frame_gallery, ui.region_edit
ui/main_window   ← ui.single_mode, ui.batch_mode, ui.frame_manager
main             ← constants, ui.main_window
```

---

## Spec

### Data model

```python
Slot:
    path: str | None   # đường dẫn tuyệt đối tới file ảnh
    zoom: float        # multiplier trên cover scale (ZOOM_MIN=1.0 … ZOOM_MAX=4.0)
    dx, dy: float      # pan offset tính bằng pixel frame

PtbItem:
    frame_path: str
    windows: list[Shape]   # vùng fill (shapes.py), top→bottom; parallel với slots
    slots: list[Slot]      # parallel với windows
```

> `windows` là `list[Shape]`, KHÔNG còn là tuple `(x0,y0,x1,y1)`. Mỗi Shape có
> `bounds()`, `contains(x,y)`, `clip_path()`, `to_dict()`. Cover-fit/zoom/pan dùng
> `bounds()`; clip khi compose dùng `clip_path()`. `compose_strip` nhận Shape qua
> duck-typing (`hasattr(win,"bounds")`) nên vẫn đọc được tuple cũ (legacy cache).

### Zoom invariant

`slot.zoom` là **multiplier trên cover scale**, không phải absolute scale.
- `zoom=1.0` → ảnh vừa khít window (minimum, không lộ nền)
- Slider 0..200 → zoom qua exponential mapping: `zoom = 2^(v/200 * log2(ZOOM_MAX))`
- Sau mọi thay đổi zoom/pan phải gọi `canvas.clamp_slot(idx)` để enforce bounds

### Fill region resolution (QUAN TRỌNG)

Vùng fill của một frame lấy qua **`models.resolve_regions(path) -> list[Shape]`**:
1. Nếu có **manual override** trong `frames_meta.json` → dùng nó (đè auto-detect).
2. Nếu không → `frame_utils.detect_windows(path)` (auto) rồi bọc thành `RectShape`.

UI (SingleMode/BatchMode) phải gọi `resolve_regions`, **không** gọi thẳng `detect_windows`.

`frame_utils.detect_windows(path)` (auto, ~80% chính xác) phân tích alpha channel:
1. Scan từng hàng → hàng nào >30% pixel transparent → là "window row"
2. Nhóm hàng liên tiếp → bands dọc (lọc band <3% chiều cao)
3. Mỗi band → scan cột tìm left/right boundary
4. Kết quả cache vào `frames_cache.json` (key = filename + mtime)

### Meta store (`frames_meta.json`)

Tách RIÊNG khỏi `frames_cache.json` để "xóa cache dò lại" không mất sửa tay. Key = basename:
```json
{ "<file>.png": { "display_name": "Tên khung", "regions": [ <shape dict>, ... ] } }
```
- `regions` có → override authoritative (sửa tay); không có → fallback auto-detect.
- `display_name` độc lập, dùng cho hiển thị (không đổi tên file).
- API trong `models.py`: `resolve_regions`, `get/set/clear_manual_regions`, `frame_display_name`, `set_display_name`, `delete_frame_meta`.

### Compositing pipeline

`frame_utils.compose_strip(frame, windows, slots, fmt)`:
1. Tạo canvas (`ARGB32` nếu PNG, `RGB32` nếu JPG, fill trắng)
2. Với mỗi (window, slot): cover_fit theo `bounds()` → áp zoom+pan → `setClipPath(clip_path())` → `drawImage`
3. Vẽ frame PNG lên trên cùng (frame luôn ở layer trên)

### Frame format

- Kích thước chuẩn: **880×2650 px**, PNG với alpha channel
- Vùng trong suốt (alpha ≤ 16) = ô hiển thị ảnh
- Viền/branding = vùng đục (alpha > 16)
- Tên file đặt trong `frames/`, chỉ đọc `.png`
- App phát hiện ô tự động; nếu sai có thể sửa tay ở FrameManager (Quản lý khung)

### FrameManager — Quản lý khung (CRUD + sửa vùng)

- **Create**: nhập PNG vào `frames/` (tự thêm hậu tố nếu trùng tên).
- **Read**: `FrameGallery` list `frames/*.png`.
- **Update**: đổi tên hiển thị (`set_display_name`); sửa vùng fill bằng `RegionEditorCanvas`.
- **Delete**: xóa file + `delete_frame_meta` + `forget_cache`.
- `RegionEditorCanvas`: thêm/di chuyển/resize/xóa vùng, chọn hình (rect/elip/sao/đa giác);
  `[↺ Tự động lại]` nạp lại từ auto-detect; `[💾 Lưu vùng]` → `set_manual_regions`.
- `FrameManager.framesChanged` → reload gallery của SingleMode/BatchMode (xem `main_window.py`).

### Sửa vùng ngay trong lúc ghép (StripCanvas/StripEditor)

- Logic sửa vùng nằm ở **`ui/region_edit.py :: RegionEditMixin`** (state machine
  idle/creating/creating_poly/moving/resizing), dùng chung bởi `RegionEditorCanvas`
  **và** `StripCanvas`. Mixin không import `models`; host cài hook để persist + đồng bộ.
- `StripEditor` có toggle **"Sửa ảnh / Sửa vùng"** (`set_region_mode`). Region mode dùng
  cùng thao tác kéo chuột như sửa ảnh nên cần toggle để tránh xung đột.
- **Auto-save**: trong StripCanvas, mọi thay đổi vùng gọi `_on_region_mutated()` →
  `clamp_slot` lại các ô + `set_manual_regions(item.frame_path, item.windows)` (ghi ngay vào khung).
- **windows ↔ slots song song**: thêm vùng → thêm `Slot()` + `_slot_imgs`; xóa vùng → bỏ cả ba.
  Luôn đi qua hook `_on_region_added/_on_region_removed`, KHÔNG sửa list trực tiếp.
- **SingleMode** có `[🗑 Xóa khung]` → `models.delete_frame` (xóa file PNG) + `framesChanged`.
  **BatchMode** có `[🗑 Xóa PTB]` → bỏ PtbItem khỏi `self.items` (KHÔNG xóa file khung).
- `BatchMode._generate` deep-copy shapes mỗi PtbItem (`shape_from_any(s.to_dict())`) → sửa vùng
  1 PTB không lây sang PTB khác cùng khung.
- MainWindow `_reload_all_galleries()` nối với `framesChanged` của mọi mode.

### Output

- Single export: `output/photobooth.png` (hoặc `.jpg`)
- Batch export: `output/PTB_001.png`, `PTB_002.png`, ...

---

## Project Rules

### Khi sửa `frame_utils.py`
- Không import gì từ local project (models, constants, ui, shapes)
- Public API: `detect_windows`, `cover_fit`, `compose_strip`, `load_image`, `forget_cache`
- Khi đổi logic detect/compose → xóa `frames_cache.json` để force re-detect
  (KHÔNG xóa `frames_meta.json` — đó là sửa tay của người dùng)

### Khi sửa `shapes.py`
- Không import gì từ local project (chỉ `PyQt6.QtCore/QtGui` + `math`)
- Mỗi Shape phải implement: `bounds()`, `contains()`, `clip_path()`, `to_dict()`,
  và editor helpers `translate()`, `handles()`, `move_handle()`, `from_bbox()`
- Thêm Shape mới → đăng ký trong `Shape.from_dict()` và `RegionEditorCanvas._cls_for()`

### Khi sửa `models.py`
- Được import `constants`, `frame_utils`, `shapes`; KHÔNG import từ `ui/`
- Mọi state thay đổi (`slot.zoom`, `slot.dx/dy`) phải gọi `canvas.clamp_slot()` sau đó

### Khi sửa `ui/`
- Logic xử lý ảnh thuộc về `frame_utils.py`, không inline vào class GUI
- Sau mọi thay đổi data model → gọi `canvas._render()` để refresh
- Dùng `btn_style(color)` thay vì viết stylesheet QPushButton inline
- UI text dùng tiếng Việt

### Màu sắc & design tokens

```python
ACCENT  = "#0078d4"   # blue — nút chính, selection highlight
GREEN   = "#107c41"   # green — nút export
"#1e1e1e"             # background chính (dark theme)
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

1. Thêm subclass `Shape` trong `shapes.py` (implement đủ interface)
2. Đăng ký trong `Shape.from_dict()` (deserialize theo `type`)
3. Thêm vào `_SHAPE_ITEMS` và `RegionEditorCanvas._cls_for()` trong `ui/frame_manager.py`

### Bổ sung tính năng vào chức năng có sẵn

| Muốn sửa | File cần chỉnh |
|---|---|
| Cách detect ô tự động trong frame | `frame_utils.py` → `_detect_windows_impl` |
| Thứ tự ưu tiên manual vs auto | `models.py` → `resolve_regions` |
| Hình dạng vùng fill (math, clip, hit-test) | `shapes.py` |
| Cách render ảnh vào ô | `frame_utils.py` → `compose_strip` |
| Sửa vùng fill (UI thêm/di chuyển/resize) | `ui/frame_manager.py` → `RegionEditorCanvas` |
| CRUD khung (nhập/xóa/đổi tên) | `ui/frame_manager.py` → `FrameManager` |
| Thêm controls vào editor (slider, button…) | `ui/strip_editor.py` |
| Thêm tương tác lên canvas (gesture, shortcut…) | `ui/strip_canvas.py` |
| Thêm nút vào toolbar ghép ảnh | `ui/single_mode.py` / `ui/batch_mode.py` |
| Thêm loại frame mới vào gallery | `ui/frame_gallery.py` |
| Thêm hằng số toàn cục | `constants.py` |

### Widget tái sử dụng

`StripEditor` được dùng ở cả SingleMode và BatchMode. Khi thêm control vào `StripEditor`, nó tự động xuất hiện ở cả hai mode.

---

## Dependencies

```
PyQt6 >= 6.4.0    # GUI + image compositing (QImage, QPainter)
Pillow >= 9.0.0   # Chỉ dùng trong create_sample_frames.py, KHÔNG dùng trong app chính
```

App chính (`main.py` + `ui/` + `models.py` + `frame_utils.py`) chỉ dùng **PyQt6**.
