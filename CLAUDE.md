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
shapes.py               Shape → _BBoxShape → RectShape/EllipseShape; StarShape; PolygonShape; shape_from_any()
models.py               Slot, PtbItem, render_item(), cached_frame(), meta store + resolve_regions()
                        LAYOUTS, get_layout(), set_layout(), guess_layout()
frame_utils.py          detect_windows(), cover_fit(), compose_strip(), load_image(), forget_cache()

ui/
  __init__.py
  helpers.py            btn_style(), line_edit_style(), combo_style(), photo_thumb(),
                        make_checkerboard(), unique_path(), info_button(), show_shortcuts_dialog()
  region_edit.py        RegionEditMixin ← state machine sửa vùng dùng chung; _SHAPE_ITEMS, _cls_for
  viewport_zoom.py      ViewportZoomMixin ← zoom/pan khung nhìn dùng chung (2 canvas)
  frame_gallery.py      FrameThumb, FrameGallery (reload(), refresh_layout_tags(), chip filter)
  strip_canvas.py       StripCanvas  ← canvas ghép ảnh; mix ViewportZoomMixin + RegionEditMixin
  strip_editor.py       StripEditor   ← dùng chung; toggle "Sửa ảnh/Sửa vùng" + nút ℹ phím tắt
  single_mode.py        SingleMode    ← ghép 1 PTB (+ nút Xóa khung)
  batch_mode.py         BatchMode, PhotoDelegate, PhotoGrid, OverviewTile, OverviewHolder (+ Xóa PTB)
  frame_manager.py      FrameManager + RegionEditorCanvas ← CRUD khung; mix ViewportZoomMixin + RegionEditMixin
                        Signals: framesChanged, layoutChanged
  main_window.py        MainWindow    ← switch 3 mode + fan-out reload/refresh gallery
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
ui/viewport_zoom ← (chỉ PyQt6; controller thuần, KHÔNG import models)
ui/frame_gallery ← constants, models, ui.helpers       ← models (cho layout filter)
ui/strip_canvas  ← constants, models, frame_utils, ui.region_edit, ui.viewport_zoom
ui/strip_editor  ← constants, models, ui.helpers, ui.strip_canvas
ui/single_mode   ← constants, models, ui.helpers, ui.frame_gallery, ui.strip_editor
ui/batch_mode    ← constants, models, shapes, ui.helpers, ui.frame_gallery, ui.strip_editor
ui/frame_manager ← constants, models, frame_utils, shapes, ui.helpers, ui.frame_gallery, ui.region_edit, ui.viewport_zoom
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

### Số ô mỗi khung là ĐỘNG (3 / 4 / 6 …)

Số ô (`len(windows)`) khác nhau theo loại khung: **1×3 → 3**, **1×4 → 4**, **2×2 → 4**,
**2×3 → 6**. KHÔNG được hardcode 4.

- `constants.SLOTS_PER_PTB = 4` chỉ là **giá trị mặc định** cho nhãn nút lúc chưa chọn khung.
  KHÔNG dùng nó để cắt nhóm ảnh hay tạo slot.
- **SingleMode**: `PtbItem(path, windows, len(windows))`; `_load_photos` lấy `n = len(item.slots)`;
  nhãn nút "Tải N ảnh" cập nhật động theo `len(windows)` trong `_on_frame`.
- **BatchMode `_generate`**: tiêu thụ ảnh theo thứ tự, **mỗi PTB lấy đúng số ô của khung đó**
  (khung xoay vòng). Bước nhảy = `len(own)` của từng khung, KHÔNG phải hằng số — nếu không,
  khung 6 ô (2×3) sẽ **dùng lại** ảnh và khung 3 ô (1×3) sẽ **bỏ sót** ảnh.
- **Ước lượng số PTB** (`_update_setup_state`) dùng `_plan_ptbs(n_photos, slot_counts)` mô phỏng
  đúng việc xoay vòng khung với số ô khác nhau; `_selected_frame_slots()` lấy số ô (≥2) của các
  khung đã chọn theo đúng thứ tự generation.

⚠ Auto-detect chỉ đúng cho **1 cột dọc** (1×3/1×4). Khung **2×2/2×3 phải sửa vùng tay** trong
FrameManager rồi Lưu (xem mục Fill region resolution) thì số ô mới đúng 4/6.

### Zoom ảnh trong ô (Photo zoom)

`slot.zoom` là **multiplier trên cover scale**, không phải absolute scale.
- `zoom=1.0` → ảnh vừa khít window (minimum, không lộ nền)
- Slider 0..200 → zoom qua exponential mapping: `zoom = 2^(v/200 * log2(ZOOM_MAX))`
- **Lăn chuột** (khi đã chọn ô có ảnh) → zoom ảnh trong ô (`×1.1` / `×0.9`)
- Sau mọi thay đổi zoom/pan phải gọi `canvas.clamp_slot(idx)` để enforce bounds

### Viewport zoom (Canvas navigation)

Zoom/pan toàn bộ khung nhìn canvas — **KHÔNG** liên quan đến zoom ảnh trong ô.
Logic nằm ở **`ui/viewport_zoom.py :: ViewportZoomMixin`**, mix vào cả `StripCanvas`
và `RegionEditorCanvas`. Host gọi `self._init_viewport()` trong `__init__`, gọi
`self._clamp_view_pan(...)` trong `_render`, và route event qua các helper
`_view_mouse_press/move/release`, `_view_wheel`, `_view_key_press/release`
(mỗi helper trả `True` nếu đã xử lý → host fallback sang logic riêng khi `False`).
`reset_view()` và `_widget_to_frame()` cũng do mixin cung cấp.

**State (mixin sở hữu, dùng chung):**
```python
_view_zoom: float = 1.0        # hệ số zoom canvas (0.5 – 6.0)
_view_pan_x: float = 0.0       # pan offset tính bằng widget pixel
_view_pan_y: float = 0.0
_view_drag: QPoint | None      # tracking drag khi pan
_space_held: bool = False      # Space đang giữ → kéo trái để pan
```

**Phím tắt:**
| Thao tác | Tác dụng |
|---|---|
| `Ctrl + Lăn chuột` | Zoom canvas vào/ra (tâm = vị trí con trỏ) |
| `Giữ Space + Kéo trái` | Pan canvas |
| `Giữ chuột giữa + Kéo` | Pan canvas |
| `Ctrl + Space` | Fit về vừa màn hình (`reset_view()`) |

**Công thức zoom vào cursor:**
```python
factor = 1.15 or 1/1.15
cx, cy = cursor_pos - widget_center
_view_pan_x = cx + factor * (_view_pan_x - cx)
_view_pan_y = cy + factor * (_view_pan_y - cy)
_view_zoom *= factor
```

**Render:** `_scale = fit_scale * _view_zoom`. Canvas luôn tạo pixmap kích thước
widget, vẽ strip vào offset `(_ox, _oy)`, rồi translate painter trước khi vẽ overlay
→ `_widget_to_frame(pos)` vẫn đúng vì `_ox/_oy` đã tích hợp pan.

**`_clamp_view_pan`**: khi `disp_w ≤ ww` → force `pan_x = 0`; khi `disp_w > ww` →
clamp trong `±(disp_w - ww)/2` để strip không cuộn hoàn toàn ra ngoài màn hình.

### Màu nền xem trước (Preview background)

Cả hai canvas đều cho đổi màu nền xem trước qua `set_bg(value)`:

- **`StripCanvas`** (`StripEditor`): swatch "Nền xem trước" Đen/Xám/Trắng → `_bg` là mã hex,
  dùng ở `pix.fill(QColor(self._bg))` khi render.
- **`RegionEditorCanvas`** (`FrameManager`): swatch ▦ Ô caro / Đen / Xám / Trắng → `_bg` là
  `"checker"` (mặc định, hiện lưới trong suốt) **hoặc** mã hex. Khi là màu, vùng trong suốt của
  khung được preview trên nền màu đó (tô màu *sau* lưng khung thay cho checkerboard).

⚠ **Bất biến quan trọng — `set_bg` BẮT BUỘC gọi `_render()`:** vì `_render()` tạo pixmap
**cỡ-widget** tô kín bằng `_bg` rồi `setPixmap()`, pixmap này che hết `background:` của stylesheet.
Đổi `_bg` mà không re-render thì màu nền **không hề thay đổi** (bug cũ: `set_bg` chỉ gọi
`_apply_bg()` cập nhật stylesheet đã bị che). `_render()` đã guard `item/_frame_img is None`
nên gọi lúc chưa nạp khung vẫn an toàn.

### Fill region resolution (QUAN TRỌNG)

Vùng fill của một frame lấy qua **`models.resolve_regions(path) -> list[Shape]`**:
1. Nếu có **manual override** trong `frames_meta.json` → dùng nó (đè auto-detect).
2. Nếu không → `frame_utils.detect_windows(path)` (auto) rồi bọc thành `RectShape`.

UI (SingleMode/BatchMode) phải gọi `resolve_regions`, **không** gọi thẳng `detect_windows`.

`frame_utils.detect_windows(path)` — thuật toán:
1. Scan từng hàng → hàng nào >30% pixel transparent → là "window row"
2. Nhóm hàng liên tiếp → bands dọc (lọc band <3% chiều cao)
3. Mỗi band → scan cột tìm **left/right boundary duy nhất**
4. Expand mỗi window thêm `_EXPAND_FRAC=0.05` (2.5% mỗi phía), clamp vào frame
5. Kết quả cache vào `frames_cache.json` (key = filename + mtime)

**Giới hạn auto-detect:**
- ✅ **1×3, 1×4** — phát hiện chính xác (các ô xếp 1 cột dọc)
- ❌ **2×2, 2×3** — mỗi band dọc chỉ cho ra 1 left/right bound → 2 ô cạnh nhau
  bị gộp thành 1 ô rộng. Cần **sửa tay trong FrameManager** cho các khung loại này.

### Frame layout classification

Phân loại loại khung để lọc trong gallery.

**Nguồn phân loại (thứ tự ưu tiên):**
1. Tag thủ công trong `frames_meta.json` (trường `"layout"`).
2. **Suy ra từ TÊN FILE** — fallback tự động: tên chứa `\d[x×]\d` (vd `1x4 (3).png`,
   `2X2_blue.png`) → tag tương ứng nếu nằm trong `LAYOUTS`. Đây là cách phân loại mặc
   định khi import hàng loạt frame đã đặt tên sẵn — không cần gán tay từng cái.

**API trong `models.py`:**
```python
LAYOUTS: list[str] = ["1×3", "1×4", "2×2", "2×3"]
layout_from_name(path) -> str | None    # suy layout từ tên file ('1x4 (3).png' → '1×4')
get_layout(path) -> str | None          # tag thủ công, NẾU KHÔNG có thì suy từ tên file
set_layout(path, layout: str | None)    # lưu tag thủ công (None = xóa tag)
guess_layout(regions: list) -> str | None  # tự đoán từ HÌNH HỌC vùng đang load
```

> `get_layout` chỉ ghi đĩa khi user gán tay (`set_layout`). Phân loại theo tên là
> suy ra lúc đọc (`frames_meta.json` vẫn rỗng) → đổi tên file là đổi luôn phân loại.
> Regex dùng `[x×]` (chữ 'x' ASCII hoặc dấu '×'); chỉ nhận giá trị có trong `LAYOUTS`
> (vd `3x3` → None vì chưa hỗ trợ).

**Logic `guess_layout`:**
- 3 vùng → `1×3`
- 4 vùng, x-center gần nhau (spread ≤ 25% frame_w) → `1×4`
- 4 vùng, x-center 2 nhóm xa (spread > 25% frame_w) → `2×2`
- 6 vùng → `2×3`
- Khác → `None` (không đoán được)

> ⚠️ `guess_layout` cho `2×2` chỉ đúng khi vùng đã được sửa tay đúng — vì
> auto-detect gộp 2 cột thành 1 vùng rộng.

**UI:**
- `FrameGallery`: chip filter `Tất cả | 1×3 | 1×4 | 2×2 | 2×3` — hiện trên search bar,
  áp dụng cho cả 3 mode. Chip active = chỉ hiện frame có đúng tag đó; "Tất cả" = show all.
- `FrameManager` panel trái: combo "Loại khung" + nút "🔍 Tự đoán".
  Chọn combo → auto-save ngay (`_save_layout` → `set_layout` → `layoutChanged.emit()`).
- `FrameManager.layoutChanged` signal → `MainWindow._refresh_layout_filters()` →
  gọi `refresh_layout_tags()` trên gallery của SingleMode và BatchMode
  (nhẹ hơn `framesChanged` — không rebuild grid, chỉ re-apply filter).

**Thêm loại mới (ví dụ 3×3):**
1. Thêm vào `LAYOUTS` trong `models.py` (tự động bật cả phân loại theo tên `3x3`)
2. Cập nhật logic `guess_layout` nếu cần

### Meta store (`frames_meta.json`)

Tách RIÊNG khỏi `frames_cache.json` để "xóa cache dò lại" không mất sửa tay. Key = basename:
```json
{
  "<file>.png": {
    "display_name": "Tên khung",
    "layout": "1×4",
    "regions": [ <shape dict>, ... ]
  }
}
```
- `regions` có → override authoritative (sửa tay); không có → fallback auto-detect.
- `display_name` độc lập, dùng cho hiển thị (không đổi tên file).
- `layout` → tag phân loại; không có = chưa phân loại.
- API trong `models.py`: `resolve_regions`, `get/set/clear_manual_regions`,
  `frame_display_name`, `set_display_name`, `get/set_layout`, `guess_layout`, `delete_frame_meta`.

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
- Xóa `frames_cache.json` để force re-detect (KHÔNG xóa `frames_meta.json`)

### FrameManager — Quản lý khung (CRUD + sửa vùng + phân loại)

- **Create**: nhập PNG vào `frames/` (tự thêm hậu tố nếu trùng tên).
- **Read**: `FrameGallery` list `frames/*.png`.
- **Update**: đổi tên hiển thị; sửa vùng fill bằng `RegionEditorCanvas`; gán loại khung.
- **Delete**: xóa file + `delete_frame_meta` + `forget_cache`.
- `RegionEditorCanvas`: thêm/di chuyển/resize/xóa vùng, chọn hình (rect/elip/sao/đa giác) +
  **viewport zoom** đầy đủ (Ctrl+Scroll, Space+drag, Ctrl+Space).
- Layout combo + "🔍 Tự đoán": gán/đoán loại khung → lưu ngay → `layoutChanged`.
- `FrameManager.framesChanged` → reload gallery cả 3 mode (add/delete frame).
- `FrameManager.layoutChanged` → chỉ refresh_layout_tags (không rebuild grid).

### Hiệu năng gallery (QUAN TRỌNG — tránh đơ app)

Với hàng trăm khung, dựng lại thumbnail là điểm nghẽn chính. Hai cơ chế bắt buộc giữ:

- **`frame_gallery._ICON_CACHE`** (module-level, key = `(path, mtime)`): mỗi PNG chỉ giải mã
  **một lần** cho cả 3 gallery và mọi lần reload. Sửa file (mtime đổi) → tự giải mã lại.
- **`FrameGallery.reload()` DIFF, không rebuild toàn bộ**: tái dùng `FrameThumb` đang có,
  chỉ tạo thumb cho khung MỚI và bỏ thumb của khung đã xóa (`_drop_thumbs`). Reload **không**
  được `_thumbs.clear()` rồi tạo lại tất cả.

> ⚠ Trước đây `reload()` xóa sạch rồi dựng lại → mỗi lần xóa 1 khung phải giải mã lại **toàn bộ**
> PNG ở **cả 3 gallery** (~4s/gallery × 3 ≈ 12s) → app đơ, tưởng "không xóa được". KHÔNG quay lại
> kiểu rebuild-all. `reload()` clear `self.selected` (giữ đúng ngữ nghĩa cũ) để tránh BatchMode
> resolve lại vùng cho mọi khung đang chọn.

### Sửa vùng ngay trong lúc ghép (StripCanvas/StripEditor)

- Logic sửa vùng nằm ở **`ui/region_edit.py :: RegionEditMixin`** (state machine
  idle/creating/creating_poly/moving/resizing), dùng chung bởi `RegionEditorCanvas`
  **và** `StripCanvas`. Mixin không import `models`; host cài hook để persist + đồng bộ.
- `StripEditor` có toggle **"Sửa ảnh / Sửa vùng"** + nút **ℹ** mở popup hướng dẫn phím tắt.
- **Auto-save**: trong StripCanvas, mọi thay đổi vùng gọi `_on_region_mutated()` →
  `clamp_slot` lại các ô + `set_manual_regions(item.frame_path, item.windows)` (ghi ngay vào khung).
- **windows ↔ slots song song**: thêm vùng → thêm `Slot()` + `_slot_imgs`; xóa vùng → bỏ cả ba.
  Luôn đi qua hook `_on_region_added/_on_region_removed`, KHÔNG sửa list trực tiếp.
- **SingleMode** có `[🗑 Xóa khung]` → `models.delete_frame` (xóa file PNG) + `framesChanged`.
  **BatchMode** có `[🗑 Xóa PTB]` → bỏ PtbItem khỏi `self.items` (KHÔNG xóa file khung).
- `BatchMode._generate` deep-copy shapes mỗi PtbItem (`shape_from_any(s.to_dict())`) → sửa vùng
  1 PTB không lây sang PTB khác cùng khung.
- MainWindow `_reload_all_galleries()` nối với `framesChanged` của mọi mode.

### Tái sử dụng code (DÙNG, đừng inline lại)

Trước khi viết QSS/dialog/canvas-logic mới, kiểm tra các điểm dùng chung sau:

- **Mixin canvas**: `ViewportZoomMixin` (zoom/pan khung nhìn) + `RegionEditMixin` (sửa vùng).
  Canvas mới mix vào theo thứ tự `class C(ViewportZoomMixin, RegionEditMixin, QLabel)`;
  gọi `_init_viewport()` + `_init_region_edit()` trong `__init__`. Cả hai là controller
  thuần — KHÔNG import `models`; host nối qua hook.
- **Kế thừa Shape**: hình mới dạng bbox kế thừa `_BBoxShape` (chỉ override
  `contains`/`clip_path` + đặt `type`); hình tự do kế thừa thẳng `Shape`.
- **Helpers UI dùng chung** (`ui/helpers.py`): `btn_style()`, `line_edit_style()`,
  `combo_style()` (QComboBox), `info_button(cb)` (nút ℹ), `show_shortcuts_dialog(parent, sections)`
  (popup phím tắt theo dữ liệu), `unique_path()` (chống ghi đè), `make_checkerboard()`.
  KHÔNG dán lại QSS combo/nút ℹ hay dựng lại dialog phím tắt bằng tay.

### Output

- Single export: hộp thoại lưu mặc định tên `photobooth.png` (hoặc `.jpg`) trong thư mục
  xuất gần nhất (`SingleMode._last_export_dir`, khởi đầu `output/`). Tên mặc định đi qua
  `helpers.unique_path()` → tự thêm `_1/_2/...` nếu trùng, **không đè file cũ**. Sau khi lưu,
  nhớ lại thư mục đó cho lần xuất sau.
- Batch export: `PTB_<N>.png/.jpg` vào thư mục chọn. `N` bắt đầu từ
  `_next_ptb_index(folder)` = (số PTB lớn nhất đang có trong thư mục) + 1 → lần xuất sau **nối
  tiếp số**, không ghi đè lần trước.

> ⚠ Bất biến: mọi đường xuất file phải chống ghi đè — single dùng `unique_path`, batch dùng
> `_next_ptb_index`. KHÔNG xuất ra tên cố định.

---

## Project Rules

### Khi sửa `frame_utils.py`
- Không import gì từ local project (models, constants, ui, shapes)
- Public API: `detect_windows`, `cover_fit`, `compose_strip`, `load_image`, `forget_cache`
- Khi đổi logic detect/compose → xóa `frames_cache.json` để force re-detect
  (KHÔNG xóa `frames_meta.json` — đó là sửa tay + layout tag của người dùng)
- `_EXPAND_FRAC = 0.05` — tăng kích thước vùng auto-detect thêm 5% (2.5% mỗi phía)

### Khi sửa `shapes.py`
- Không import gì từ local project (chỉ `PyQt6.QtCore/QtGui` + `math`)
- Mỗi Shape phải implement: `bounds()`, `contains()`, `clip_path()`, `to_dict()`,
  và editor helpers `translate()`, `handles()`, `move_handle()`, `from_bbox()`
- Thêm Shape mới → đăng ký trong `Shape.from_dict()` và `RegionEditorCanvas._cls_for()`

### Khi sửa `models.py`
- Được import `constants`, `frame_utils`, `shapes`; KHÔNG import từ `ui/`
- Mọi state thay đổi (`slot.zoom`, `slot.dx/dy`) phải gọi `canvas.clamp_slot()` sau đó
- Layout tag nằm cùng entry với `display_name`/`regions` trong `frames_meta.json`

### Khi sửa `ui/`
- Logic xử lý ảnh thuộc về `frame_utils.py`, không inline vào class GUI
- Sau mọi thay đổi data model → gọi `canvas._render()` để refresh
- Dùng `btn_style(color)` thay vì viết stylesheet QPushButton inline
- UI text dùng tiếng Việt
- **Viewport zoom**: cả `StripCanvas` và `RegionEditorCanvas` đều có viewport zoom —
  khi thêm canvas mới tương tự hãy mix cùng pattern (`_view_zoom`, `_view_pan_*`, `_space_held`,
  `reset_view()`, `_clamp_view_pan()`). Tái sử dụng bằng mixin nếu cần dùng ở nhiều nơi.
- **Nút ℹ phím tắt**: dùng `QToolButton` tròn 26×26, nối với `_show_shortcuts()` mở `QDialog`
  dạng bảng key/desc. Pattern có sẵn ở `StripEditor` và `FrameManager`.

### Màu sắc & design tokens

```python
ACCENT  = "#0078d4"   # blue — nút chính, selection highlight, chip filter active
GREEN   = "#107c41"   # green — nút export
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

1. Thêm subclass `Shape` trong `shapes.py` (implement đủ interface)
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
| Sửa vùng fill (UI thêm/di chuyển/resize) | `ui/frame_manager.py` → `RegionEditorCanvas` |
| CRUD khung (nhập/xóa/đổi tên/gán loại) | `ui/frame_manager.py` → `FrameManager` |
| Thêm controls vào editor (slider, button…) | `ui/strip_editor.py` |
| Thêm tương tác lên canvas (gesture, shortcut…) | `ui/strip_canvas.py` |
| Viewport zoom / pan canvas | `StripCanvas.reset_view`, `_clamp_view_pan`, `wheelEvent`, `keyPressEvent` |
| Màu nền xem trước canvas | `set_bg()` (StripCanvas + RegionEditorCanvas) — PHẢI gọi `_render()` |
| Thêm nút vào toolbar ghép ảnh | `ui/single_mode.py` / `ui/batch_mode.py` |
| Bộ lọc gallery theo loại khung | `ui/frame_gallery.py` → `_apply_filter`, `_set_layout_filter` |
| Thêm loại frame vào gallery | `ui/frame_gallery.py` |
| Thêm hằng số toàn cục | `constants.py` |

### Widget tái sử dụng

`StripEditor` được dùng ở cả SingleMode và BatchMode. Khi thêm control vào `StripEditor`, nó tự động xuất hiện ở cả hai mode.

`FrameGallery` được dùng ở cả 3 mode. Chip filter layout nằm trong `FrameGallery` → tự động có ở mọi nơi dùng gallery.

---

## Dependencies

```
PyQt6 >= 6.4.0    # GUI + image compositing (QImage, QPainter)
Pillow >= 9.0.0   # Chỉ dùng trong create_sample_frames.py, KHÔNG dùng trong app chính
```

App chính (`main.py` + `ui/` + `models.py` + `frame_utils.py`) chỉ dùng **PyQt6**.
