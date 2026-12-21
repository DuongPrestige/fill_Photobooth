# Spec — Fill Photobooth

> Cách hoạt động chi tiết của từng chức năng. Tài liệu liên quan:
> [ARCHITECTURE.md](ARCHITECTURE.md) (cấu trúc tầng) ·
> [RULES.md](RULES.md) (quy tắc + hướng dẫn phát triển) ·
> [AGENTS.md](AGENTS.md) (tổng quan — source of truth).

## Data model

```python
Slot:
    path: str | None   # đường dẫn tuyệt đối tới file ảnh
    zoom: float        # multiplier trên cover scale (ZOOM_MIN=1.0 … ZOOM_MAX=4.0)
    dx, dy: float      # pan offset tính bằng pixel frame
    rotation: float    # độ, xoay ảnh trong ô
    brightness: float  # -100..100, 0 = giữ nguyên (đường cong gamma)
    saturation: float  # -100 (đen trắng)..100 (gấp đôi màu), 0 = giữ nguyên
    # copy_from(other) — copy ảnh + mọi chỉnh sửa (dùng khi đổi khung)
    # render_dict(img) — dict cho frame_utils.compose_* (nguồn DUY NHẤT)

PtbItem:
    frame_path: str | None # None = tờ A4 không khung
    windows: list[Shape]   # vùng fill (shapes.py), top→bottom; parallel với slots
    slots: list[Slot]      # parallel với windows
    canvas_size: (w, h)    # chỉ tờ A4: px @300 DPI (2480×3508)
    sheet_spec: SheetSpec  # chỉ tờ A4: bản sao bố cục của riêng tờ (sheet_layout)
    # swap_slots(a, b) — đổi nguyên object Slot (ảnh mang theo khung cắt/màu/bản làm nét)
```

> `windows` là `list[Shape]`, KHÔNG còn là tuple `(x0,y0,x1,y1)`. Mỗi Shape có
> `bounds()`, `contains(x,y)`, `clip_path()`, `to_dict()`. Cover-fit/zoom/pan dùng
> `bounds()`; clip khi compose dùng `clip_path()`. `compose_strip` nhận Shape qua
> duck-typing (`hasattr(win,"bounds")`) nên vẫn đọc được tuple cũ (legacy cache).

## Số ô mỗi khung là ĐỘNG (3 / 4 / 6 …)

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

## Zoom ảnh trong ô (Photo zoom)

`slot.zoom` là **multiplier trên cover scale**, không phải absolute scale.
- `zoom=1.0` → ảnh vừa khít window (minimum, không lộ nền)
- Slider 0..200 → zoom qua exponential mapping: `zoom = 2^(v/200 * log2(ZOOM_MAX))`
- **Lăn chuột** (khi đã chọn ô có ảnh) → zoom ảnh trong ô (`×1.1` / `×0.9`)
- Sau mọi thay đổi zoom/pan phải gọi `canvas.clamp_slot(idx)` để enforce bounds

## Viewport zoom (Canvas navigation)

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

## Màu nền xem trước (Preview background)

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

## Fill region resolution (QUAN TRỌNG)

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

## Frame layout classification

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

## Meta store (`frames_meta.json`)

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

## Compositing pipeline

`frame_utils.compose_strip(frame, windows, slots, fmt)`:
1. Tạo canvas (`ARGB32` nếu PNG, `RGB32` nếu JPG, fill trắng)
2. Với mỗi (window, slot) (`draw_slots`): phủ kín ô theo `bounds()` (`cover_base`) → áp zoom+pan+xoay →
   `setClipPath(clip_path())` → `drawImage`
3. Vẽ frame PNG lên trên cùng (frame luôn ở layer trên)

## Frame format

- Kích thước chuẩn: **880×2650 px**, PNG với alpha channel
- Vùng trong suốt (alpha ≤ 16) = ô hiển thị ảnh
- Viền/branding = vùng đục (alpha > 16)
- Tên file đặt trong `frames/`, chỉ đọc `.png`
- App phát hiện ô tự động; nếu sai có thể sửa tay ở FrameManager (Quản lý khung)
- Xóa `frames_cache.json` để force re-detect (KHÔNG xóa `frames_meta.json`)

## FrameManager — Quản lý khung (CRUD + sửa vùng + phân loại)

- **Create**: nhập PNG vào `frames/` (tự thêm hậu tố nếu trùng tên).
- **Read**: `FrameGallery` list `frames/*.png`.
- **Update**: đổi tên hiển thị; sửa vùng fill bằng `RegionEditorCanvas`; gán loại khung.
- **Delete**: xóa file + `delete_frame_meta` + `forget_cache`.
- `RegionEditorCanvas`: thêm/di chuyển/resize/xóa vùng, chọn hình (rect/elip/sao/đa giác) +
  **viewport zoom** đầy đủ (Ctrl+Scroll, Space+drag, Ctrl+Space).
- Layout combo + "🔍 Tự đoán": gán/đoán loại khung → lưu ngay → `layoutChanged`.
- `FrameManager.framesChanged` → reload gallery cả 3 mode (add/delete frame).
- `FrameManager.layoutChanged` → chỉ refresh_layout_tags (không rebuild grid).

## Hiệu năng gallery (QUAN TRỌNG — tránh đơ app)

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

## Sửa vùng ngay trong lúc ghép (StripCanvas/StripEditor)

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
- **BatchMode** có `[Đổi khung]` trong màn sửa từng PTB → chọn một frame khác bằng
  `FrameGallery(multi=False)`, tạo `PtbItem` mới từ `resolve_regions(frame_path)` và copy ảnh + mọi chỉnh sửa
  (`Slot.copy_from`) theo thứ tự slot. Nếu khung mới ít ô hơn và các ô dư đang có ảnh, phải hỏi xác nhận vì ảnh dư sẽ bị
  bỏ khỏi PTB hiện tại (không xóa file ảnh gốc).
- `BatchMode._generate` deep-copy shapes mỗi PtbItem (`shape_from_any(s.to_dict())`) → sửa vùng
  1 PTB không lây sang PTB khác cùng khung.
- MainWindow `_reload_all_galleries()` nối với `framesChanged` của mọi mode.

## Tái sử dụng code (DÙNG, đừng inline lại)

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
- **Thuộc tính ô ảnh** (`models.Slot`): thêm thuộc tính mới cho ô → sửa `__init__`,
  `reset_transform`/`reset_geometry`, `copy_from`, `render_dict` trong `Slot` rồi đọc nó trong
  `frame_utils.draw_slots`. KHÔNG tự dựng dict slot hay copy từng field ở mode/canvas.
- **Đặt ảnh vào ô**: `models.assign_paths(item, paths, start, …)` (logic) +
  `StripEditor.place_photos(paths, start)` (UI: thả / dán / "Đổi ảnh ô này" / dải ảnh / double-click
  ô trống). KHÔNG tự gán `slot.set_photo` + reload canvas ở mode.
- **Giới hạn kéo/zoom ảnh**: `frame_utils.cover_base` + `clamp_transform` (dùng bởi
  `StripCanvas.clamp_slot`, `models.clamp_slot_to_window`, `draw_slots`, `models.slot_print_factor`).
  Kích thước ảnh đưa vào = `models.photo_content_size` (phần ảnh thật sau khi cắt viền trong suốt).
- **Nhận ảnh từ ngoài**: `ui/file_drop.install_image_drop(widgets, cb)` (kéo thả) +
  `paths_from_clipboard()` (dán); lọc/sắp xếp ở `models.collect_image_paths`. Kho ảnh nhập dùng
  `batch_widgets.PhotoPool`; dải ảnh kéo vào ô dùng `PhotoTray`.
- **Hộp thoại tiếng Việt**: `helpers.ask_choice(parent, title, text, [nút…])` (nút cuối = Hủy/Esc)
  và `helpers.ask_text(...)`. KHÔNG dùng `QMessageBox.question` (nút Yes/No tiếng Anh) cho chỗ mới.
- **JSON trên đĩa**: `frame_utils.read_json(path, default, backup_corrupt)` +
  `write_json_atomic(path, data)` (ghi file tạm rồi `os.replace`) — meta, cache, preset A4.
  `backup_corrupt=True`: nội dung hỏng → đổi tên `<file>.bak` (tên chưa dùng) + `JsonCorrupt`; không
  mở được (bị khóa) → `JsonUnreadable` → nơi gọi KHÔNG ghi đè file.
- **Xuất ảnh đánh số**: `batch_widgets.export_numbered(parent, items, folder, prefix, fmt, label)`
  (Batch `PTB`, A4 `A4`).
- **Vẽ viền ô**: `strip_canvas.paint_slot_outlines(...)` (canvas, ô xem trước A4, hộp thoại bố cục).

## Output

- Single export: hộp thoại lưu mặc định tên `photobooth.png` (hoặc `.jpg`) trong thư mục
  xuất gần nhất (`SingleMode._last_export_dir`, khởi đầu `output/`). Tên mặc định đi qua
  `helpers.unique_path()` → tự thêm `_1/_2/...` nếu trùng, **không đè file cũ**. Sau khi lưu,
  nhớ lại thư mục đó cho lần xuất sau.
- Batch export: `PTB_<N>.png/.jpg` vào thư mục chọn qua `batch_widgets.export_numbered`. `N` bắt
  đầu từ `next_numbered_index(folder, "PTB")` = (số PTB lớn nhất đang có trong thư mục) + 1 → lần
  xuất sau **nối tiếp số**, không ghi đè lần trước.

- A4 export: `A4_<N>.png/.jpg` (cùng `export_numbered`, prefix `A4`),
  ảnh gắn **300 DPI** (`frame_utils.set_print_dpi`). PDF mặc định `a4_3x3.pdf` / `a4_1anh.pdf`
  (theo `SheetSpec.slug()`, `a4.pdf` nếu nhiều bố cục) qua `unique_path`.

> ⚠ Bất biến: mọi đường xuất file phải chống ghi đè — single dùng `unique_path`, batch / A4 dùng
> `export_numbered` (`next_numbered_index`). KHÔNG xuất ra tên cố định.

## Xuất PDF A4 in màu (BatchMode — chức năng BỔ SUNG)

Nút **🖨 Xuất PDF A4** ở trang overview (cạnh nút PNG/JPG, KHÔNG thay thế nó) → `BatchMode._export_pdf`
→ `ui/pdf_export.py`. Xuất **1 file PDF nhiều trang A4 dọc**, mỗi photobooth strip ở **kích thước
vật lý cố định** để cắt máy.

**Kích thước cố định theo loại** (hằng số `constants.PDF_LAYOUT`, giữ tỷ lệ khung — KHÔNG méo):

| Loại | mode | Trên giấy | Số/trang |
|---|---|---|---|
| 1×4 | `stack` | **nằm ngang** (xoay 90°), xếp chồng **sát nhau**, căn giữa | **5 hoặc 6** (user chọn) |
| 2×2 | `grid` | đứng, lưới 2 cột, cố định 95×141mm | 4 |
| 2×3 | `grid` | đứng, lưới 2 cột, cố định 95×116mm | 4 |

> **1×4 có 2 lựa chọn** (combo "1×4/trang" cạnh nút PDF, `PDF_1XN_PER_PAGE_CHOICES`):
> - **6/trang** → auto-fit co nhỏ ≈ **4.75×14.25cm** (giữ tỷ lệ 3:1; 6×5=30cm > A4 nên không thể đúng 5×15).
> - **5/trang** → dùng kích thước thật **đúng 5×15cm** (`PDF_LAYOUT["1×4"].strip_mm`).
>
> Ô cố định, in thiếu thì fill từ ô trên cùng; cả khối căn giữa dọc. 2×2 dùng tỷ lệ khung thật (~1.4825) → cao 14.1cm.
>
> **Độ đều (Placement.fill):** frame gốc cùng loại có tỷ lệ khác nhau (1×4 đo được 2.68–3.03; 2×2: 1.41–1.78).
> - **1×4 (stack): `fill=True`** → ảnh lấp đầy đúng ô → **mọi strip BẰNG NHAU** (frame lệch tỷ lệ co giãn nhẹ, ≤~12%). Hợp cắt máy.
> - **2×2/2×3 (grid): `fill=False`** → contain-fit giữ tỷ lệ (không méo); ô cắt cùng size nhưng ảnh bên trong có thể to nhỏ khác nhau nếu frame lệch tỷ lệ.
> Muốn 2×N cũng đều tuyệt đối → đổi grid sang fill, hoặc chuẩn hóa frame gốc về 1 tỷ lệ.

**Pipeline (`ui/pdf_export.py`):**
- `item_layout(item)` = `get_layout` → `guess_layout` → suy theo `len(windows)`.
- `plan_pages(items)` (THUẦN, test được) tách 2 nhánh, trả `list[list[Placement]]` (toạ độ mm):
  - `_plan_stack` (1×N): xoay ngang, ô cố định `PDF_1XN_PER_PAGE` strip/trang, fill từ ô trên cùng.
  - `_plan_grid` (2×N): kích thước cố định, shelf-pack trái→phải/xuống hàng/sang trang, **căn giữa
    ngang** mỗi hàng + **căn giữa dọc** cả trang; trộn 2×2/2×3 chung trang (lấp ô trống).
- `export_pdf(items, path, dpi=300, progress)`: `QPdfWriter` A4 portrait, margin 0 (tự quản lý lề
  qua toạ độ), `QPainter` vẽ ở **300 DPI**. mm→px = `mm/25.4*dpi`. 1×4 xoay ảnh 90° rồi contain-fit
  vào footprint. Trả `(n_pages, n_strips)`.

**Lưu ý in:** PDF đúng kích thước nhưng phải in ở **100% / "Actual size"** (KHÔNG "Fit to page")
thì cm mới chính xác — message sau khi xuất có nhắc.

> Bất biến: tên file PDF qua `unique_path` (chống ghi đè). Hằng số khổ/ lề/ size tách ở
> `constants.PDF_*` để chỉnh nhanh.

## Ghép ảnh bo góc — tờ A4 theo bố cục tùy chỉnh (A4PhotoMode)

Ghép ảnh lên tờ A4 dọc nền trắng để in rồi cắt (tên mode giữ nguyên; góc ảnh vuông).

**Bố cục** (`sheet_layout.SheetSpec`, đơn vị mm, 1 chữ số thập phân): `rows × cols`, cỡ ảnh
`cell_w_mm × cell_h_mm` (mọi ảnh trên tờ CÙNG cỡ), khe `gap_x/gap_y`, lề trái/trên
`margin_x/margin_y` (`None` = tự căn giữa). `spec_windows()` đổi sang px @300 DPI, **làm tròn từng
mép** từ toạ độ mm → ô sát nhau dùng chung 1 mép (không hở vệt trắng), 3×3 chuẩn ra đúng pixel bản cũ.
- Preset có sẵn (khóa, không sửa/xóa): **3×3 chuẩn** 58.6×88.6 mm, khe 4.8/5.3, lề 12.3/10.3 ·
  **3×3 sát nhau** (khe 0, căn giữa) · **1 ảnh full A4** 198×285 mm (lề an toàn 6 mm) ·
  **1 ảnh tràn lề** 210×297 (máy in thường sẽ xén mép — có cảnh báo).
- `validate_spec` → lỗi (chặn: hàng/cột 1–12, ≤ 60 ô, ảnh ≥ 10 mm, vượt khổ A4) + cảnh báo
  (lề < 6 mm / 0 mm, khe 0, khe < 2 mm). `fill_page` = ảnh lớn nhất vừa tờ (giữ lề an toàn 6 mm).
- **Preset người dùng**: `a4_presets.json` cạnh exe (`{"version":1,"last_used":…,"presets":[…]}`),
  riêng từng máy — KHÔNG nằm trong git, gói phát hành hay bản cập nhật (cập nhật không đụng tới).
  Đọc được UTF-8 (có/không BOM) và UTF-16 (lưu bằng PowerShell/Notepad). File hỏng (kể cả mã ANSI)
  → đổi tên `.bak` (không đè bản `.bak` cũ), báo 1 lần, dùng danh sách trống. File đang bị chương
  trình khác giữ → báo, danh sách trống tạm thời, KHÔNG ghi đè (lần sau đọc lại; đọc lại được thì
  không báo nữa). Tên preset ≤ 60 ký tự, trùng tên so theo tên đã cắt; lưu "Ghi đè" lên preset vừa
  bị xóa ở cửa sổ khác → lưu thành preset mới; đổi tên preset đã bị xóa → báo, form về "Tùy chỉnh". Mỗi lần
  lưu/đổi tên/xóa đọc lại file rồi mới ghi → 2 cửa sổ app không đè preset của nhau. Lỗi ghi (thư
  mục chỉ đọc) → báo rõ, không mất dữ liệu đang có. `last_used` = bố cục mặc định cho tờ tạo mới
  lần mở sau.
- Mỗi tờ giữ **bản sao** bố cục (`PtbItem.sheet_spec`) → sửa/xóa preset không đổi tờ đã tạo.

**Trang nhập ảnh**: `PhotoPool` (Thêm / 📋 Dán / kéo thả ảnh-thư mục / chọn theo thứ tự) + combo
"Bố cục tờ A4" + "⚙ Kích thước ảnh…" + "➕ Thêm tờ trắng" + "Tạo tờ A4 →" (chia theo số ô của bố
cục; đã có tờ → hỏi **Tạo lại / Thêm vào cuối / Hủy**).

**Trang tổng quan**: ô xem trước ghi `A4 n · 3×3 · 7/9`, viền vàng + ô trống nét đứt = tờ còn ô
trống. Thả ảnh lên 1 tờ → điền ô trống của tờ đó (dư → tờ mới ngay sau); thả ra vùng trống →
tờ mới theo bố cục đang chọn. Thanh 2: "Tờ mới: [bố cục]" + "➕ Tờ trắng" +
"⚙ Kích thước ảnh trên tờ…" + "↶ Hoàn tác bố cục".

**Đổi kích thước** (`ui/a4_layout_dialog.A4LayoutDialog`): form hàng/cột, rộng/cao (giữ tỉ lệ,
⤢ Lấp đầy tờ), khe (Sát nhau), lề (tự căn giữa); ô mm nhận cả `,` và `.`; xem trước trực tiếp bằng
ảnh của tờ thuộc phạm vi (bản sao — Hủy không đổi gì) + nét chấm lề an toàn; lỗi đỏ khóa "Áp dụng",
cảnh báo vàng vẫn cho áp dụng; 💾 Lưu / ✏ Đổi tên / 🗑 Xóa preset. **Phạm vi**: tờ đang sửa · tất cả
tờ · từng nhóm cùng bố cục (nhãn ghi cả khe/lề + tên preset để phân biệt "3×3 chuẩn" với "3×3 sát
nhau") · chỉ tờ tạo mới; "Dùng làm mặc định khi tạo tờ mới" (phạm vi "chỉ tờ tạo mới" luôn bật, đổi
sang phạm vi khác thì trả lại lựa chọn trước đó). **Enter** trong ô số chỉ xác nhận giá trị — không
đóng hộp thoại (áp dụng = bấm nút). Preset đã bị đổi/xóa ở nơi khác → form coi là "Tùy chỉnh".
Bố cục mặc định chỉ được lưu khi áp dụng thành công (Hủy ở câu hỏi bớt ô → không đổi gì).
- Áp dụng = `models.apply_sheet_spec(items, indices, spec)` → **không mất ảnh**: cùng số ô → đổi
  tại chỗ (dx/dy co giãn theo ô rồi giới hạn lại); 1 tờ bớt ô → hỏi **Chuyển sang tờ mới / Bỏ ảnh
  dư / Hủy**; nhiều tờ đổi số ô → mỗi **cụm tờ có ảnh liền nhau** được dồn ảnh theo thứ tự vào các
  tờ mới đặt đúng chỗ cụm đó; tờ trắng và tờ không đổi số ô đổi tại chỗ và ngắt cụm → ảnh không nhảy
  qua tờ trắng / sang nhóm khác.
- `snapshot_items(items, indices)` trước khi áp dụng (chỉ các tờ trong phạm vi, gồm cả góc xoay) →
  "↶ Hoàn tác bố cục" (1 bước; khôi phục xong giới hạn lại ô cho khỏi hở nền). Mất khi đặt/xóa ảnh,
  thêm/xóa tờ hoặc chỉnh khung cắt (zoom / kéo / xoay / đặt lại — `StripEditor.slotEdited`).
- Đang sửa 1 tờ khi áp dụng/hoàn tác: nạp lại (hoặc rời) editor TRƯỚC rồi mới dựng lại tổng quan
  (hộp tiến trình chạy vòng sự kiện — canvas không được giữ ô cũ).

**Sửa 1 tờ**: trái là `PhotoTray` (ảnh đã nhập, huy hiệu = số lần đang dùng trên các tờ; kéo vào ô,
double-click = đặt vào ô đang chọn) + `StripEditor(allow_region_edit=False, focus_on_click=True)`.
Dải ảnh: tiêu đề "Ảnh đã nhập (n)", **luôn 4 ảnh / hàng** (ô vuông = bề rộng dải / 4), thumbnail giữ tỉ lệ
(dọc/ngang không bị cắt), ảnh nhập giải mã thumbnail 300px. Dải và tờ nằm trong `QSplitter`: mặc định dải
rộng ≈ nửa chiều cao (ô ≈ chiều cao / 8, tự chỉnh theo chiều cao cửa sổ, tối đa 40% bề ngang). Kéo mép →
ảnh to / nhỏ theo (vẫn 4 / hàng, tối thiểu 220px); đã kéo thì giữ bề rộng đó khi mở tờ khác / đổi cỡ cửa sổ
(trong phiên).
Thanh trên: "📂 Thêm ảnh vào ô trống", "⚙ Kích thước tờ này…", "↶ Hoàn tác bố cục", "🗑 Xóa tờ A4".
Tờ 1 ảnh tự chọn ô 0. Ảnh đưa vào từ ngoài (thả / dán / chọn file — `StripEditor.photosPlaced`) tự
thêm vào danh sách ảnh (im lặng, bỏ ảnh đã có); đổi chỗ ô không thêm gì. Ảnh dư khi hết ô → vào
danh sách + thông báo. Dải ảnh chỉ cho **sao chép** khi kéo (`setSupportedDragActions(CopyAction)`)
→ kéo ra Explorer / app khác không làm mất ảnh khỏi dải.

**Xuất**: có tờ trống → hỏi "Bỏ qua tờ trống / Vẫn xuất / Hủy". PNG/JPG `A4_###` 300 DPI; PDF qua
`pdf_export.open_a4_pdf` (A4, lề 0, 300 DPI), chỉ `newPage()` ngay trước khi vẽ → không có trang
trắng thừa. In 100% / "Actual size".

## Đưa ảnh vào app: kéo thả / dán (mọi mode)

- `ui/file_drop.install_image_drop(widgets, cb)` gắn bộ lọc sự kiện: nhận file ảnh / thư mục từ
  Explorer (CopyAction — không bao giờ Move), xử lý SAU khi thả (`QTimer.singleShot(0)`) để hộp
  thoại không chạy trong vòng lặp kéo thả của Windows. Thư mục: lấy ảnh ngay trong đó (không quét
  thư mục con); sắp xếp tên tự nhiên (IMG_2 trước IMG_10); file không hỗ trợ (HEIC, txt…) bị bỏ qua
  và báo số lượng ("Bỏ qua n file không phải ảnh hỗ trợ (ảnh HEIC cần đổi sang JPG)"). Trong thư mục,
  ảnh định dạng không hỗ trợ (`constants.UNSUPPORTED_PHOTO_EXTS`: HEIC/AVIF/GIF/RAW…) cũng được đếm
  để báo; file khác (Thumbs.db…) lặng lẽ bỏ. Định dạng hỗ trợ: `constants.IMAGE_EXTS`. File đúng đuôi
  nhưng không đọc được header (0 byte, tải dở, HEIC đổi đuôi .jpg) cũng bị bỏ + báo
  (`models.is_readable_image`) — kể cả ảnh chọn bằng hộp thoại / dải ảnh (`StripEditor.place_photos`),
  nếu không ô sẽ được tính là có ảnh nhưng in ra trắng.
- **Dán** (Ctrl+V / nút 📋): file đã Copy trong Explorer → đường dẫn; đường dẫn dạng chữ; ảnh trong
  clipboard (chụp màn hình, copy từ web) → lưu PNG `cache/pasted/dan_<thời gian>.png`.
- **Danh sách ảnh** (`PhotoPool`, Ghép nhiều PTB + Ghép ảnh bo góc): thả / dán = thêm vào cuối
  (cho phép trùng để in 1 ảnh nhiều lần).
- **Ô ảnh** (`StripCanvas`, mọi editor): kéo qua → ô đích tô xanh "⬇ Thả vào ô n"; thả vào ô =
  thay ảnh ô đó (giữ độ sáng/bão hòa, đặt lại khung cắt + góc xoay, bỏ bản làm nét cũ) rồi ảnh còn
  lại điền các ô TRỐNG kế tiếp; thả ngoài ô = điền ô trống. Đang phóng to 1 ô → thả vào ô đó.
  Ctrl+V dán vào ô đang chọn. Double-click ô trống = chọn ảnh. **Alt+kéo** ô sang ô khác = đổi chỗ
  2 ảnh (Esc hủy). Chế độ Sửa vùng không nhận thả.
- App chạy quyền Administrator → Windows chặn kéo thả từ Explorer (UIPI); `PhotoPool` hiện cảnh báo.

## Photo Rotation

Every photo slot stores `rotation` in degrees in addition to path, zoom, and
pan. Rotation applies to the photo inside the slot only; frame geometry and A4
slot geometry stay fixed. The editor provides 90-degree rotate buttons plus a
free-angle spinbox, and exported PNG/JPG/PDF output uses the same transform.

## Thanh công cụ ảnh bên phải + chỉnh màu (độ sáng / bão hòa)

- `StripEditor` chia 2 cột: trái = canvas + nền xem trước + thanh sửa vùng; phải = bảng
  công cụ ảnh `photo_bar` (rộng `_PANEL_W`), chia mục **Khung hình** (zoom, xoay ±90°,
  góc), **Màu sắc** (độ sáng, độ bão hòa, "☀ Áp dụng màu cho cả tờ"), **Ảnh** (đổi ảnh,
  reset). Ở chế độ Sửa vùng bảng phải ẩn → canvas rộng ra.
- Các thanh màu sinh từ bảng `_ADJUSTMENTS` (thuộc tính Slot, nhãn, tooltip) qua
  `_make_adjuster`; handler chung `_on_adjust/_show_adjust`.
  Mỗi thanh = `_StepSlider` (lăn chuột ±1/nấc, cộng dồn touchpad; double-click → 0) +
  `QSpinBox` gõ số −100…100, đồng bộ 2 chiều; chỉ slider ghi vào `Slot`. Thêm thanh mới = 1 dòng
  `_ADJUSTMENTS` + field trong `Slot` + xử lý trong `frame_utils.adjust_photo`.
- `frame_utils.adjust_photo(img, brightness, saturation)` (Pillow, chạy trong C):
  - Độ sáng = đường cong gamma (`gamma = 2^(-v/100)`, 0.5…2.0): đen/trắng giữ nguyên,
    tông giữa sáng/tối hơn → ảnh in không bị bạc.
  - Độ bão hòa = `ImageEnhance.Color` hệ số `1 + v/100` (−100 = đen trắng, +100 = gấp đôi).
  - Alpha giữ nguyên; cache LRU theo `(QImage.cacheKey(), b, s)` (24 ảnh) → pan/zoom
    không tính lại.
- "☀ Áp dụng màu cho cả tờ" chép độ sáng + bão hòa của ô đang chọn sang mọi ô có ảnh của
  item đang sửa (tờ A4 / strip PTB). Chỉ ảnh bị chỉnh — nền trắng A4 và khung PNG không đổi.
  "↺ Reset ô" đưa cả hai về 0.
- Preview, thumbnail và PNG/JPG/PDF đều đi qua `draw_slots` → kết quả xuất = xem trước.

## Phóng to 1 ô + phím tắt xoay

- `StripEditor(focus_on_click=True)` (hiện chỉ A4PhotoMode) → `StripCanvas.focus_on_click`.
  **Chuột phải** vào ô có ảnh → `set_focus(idx)` (chuột trái = chọn/kéo ảnh như cũ): `_render_focus()` vẽ RIÊNG ô đó lấp đầy widget
  (`FOCUS_MARGIN`), đúng tỉ lệ ô in, nạp ảnh nét hơn (`FOCUS_PREVIEW_MAX_DIM`). `_scale/_ox/_oy`
  vẫn là mapping frame↔widget nên kéo ảnh / lăn chuột zoom ảnh dùng nguyên code cũ.
  Thoát: Esc, chuột phải lần nữa, bấm ra ngoài ô, nút "⤢ Xem cả tờ" (`focusChanged` → hiện/ẩn nút). ← / → sang ô
  trước/sau (bỏ ô trống). Ctrl+lăn chuột bị chặn khi đang phóng to. Vào Sửa vùng / load_item / clear → `_drop_focus()`
  (vẫn phát `focusChanged(-1)` để ẩn nút "Xem cả tờ").
- Phím tắt xoay: `QShortcut` (context `WidgetWithChildrenShortcut`) trong `StripEditor`:
  Q/E = ∓90°, Shift+Q/E = ∓1°. Ô nhập số (QSpinBox) giữ phím chữ cho việc gõ → khi con trỏ
  đang ở ô số thì Q/E không xoay. Bỏ qua khi đang ở chế độ Sửa vùng.
- Thanh bên phải: `_PANEL_W = 360`, chữ 15px (QSS `#photoPanel`).

## Làm nét ảnh bằng AI (Real-ESRGAN local)

- **Engine**: `tools/realesrgan/realesrgan-ncnn-vulkan.exe` + model `realesrgan-x4plus` (ngoài git,
  cạnh exe — cách cài ở AGENTS.md). Chạy GPU qua Vulkan; ncnn tự ưu tiên card rời. Thiếu engine →
  nút tắt + hướng dẫn trong panel.
- **Data**: `Slot.enhanced_path` (file cache), `enhance_level` ("light"/"strong"), `use_enhanced`.
  `Slot.source_path()` = bản làm nét nếu bật → `models._slot_dicts` (xuất) và `StripCanvas`
  (preview) đều đọc qua đây. `set_photo()` xóa bản làm nét; `copy_from()` giữ (đổi khung).
  Zoom/pan/xoay tính theo pixel ô, không theo pixel ảnh → đổi sang bản nét không lệch khung hình.
- **Một ảnh** (`enhance.py`): `prepare_input` đọc bằng QImageReader (tự xoay EXIF, engine không đọc
  EXIF), thu nhỏ cạnh dài ≤ `INPUT_MAX_SIDE` (1024) → engine ×4 (in "xx.xx%" ra stderr) →
  `finalize_output`: mức **Nhẹ** trộn 50% ảnh AI với ảnh phóng to thường (gói chính thức không có
  model nhẹ), giới hạn `OUTPUT_MAX_SIDE` (4096), lưu JPG 95 vào `cache/enhanced/`, `prune_cache` ≤ 2 GB.
- **Hệ số phóng khi in**: `models.slot_print_factor` = cùng công thức `cover_base` với `draw_slots`
  × zoom, tính trên phần ảnh thật (`photo_content_size` — PNG viền trong suốt bị cắt), tờ A4 tính cả
  giới hạn giải mã `A4_DECODE_HARD_MAX`. ≤1.05 đủ nét (xanh), ≤1.6 nên làm nét (vàng), >1.6 rất nên (đỏ). Hiện ở panel, cập nhật
  khi đổi ô/zoom/xoay.
- **Hàng đợi** (`ui/enhance_runner.EnhanceQueue`): chạy lần lượt bằng `QProcess` (không đơ UI),
  bỏ trùng theo (ô, ảnh) — ô đã đổi ảnh khi đang chờ thì việc cũ bị bỏ qua (`SKIPPED`, không báo
  lỗi) còn yêu cầu cho ảnh mới vẫn chạy; `pending_slots()` chỉ tính việc còn đúng ảnh; cache hit xong ngay (đồng bộ), tín hiệu `jobStarted/progress/slotDone/
  slotFailed/allDone`, `cancel()` kill tiến trình. Lỗi Vulkan → thông báo "Máy không hỗ trợ GPU".
- **Panel** (`ui/enhance_panel.EnhancePanel`, mục "LÀM NÉT (AI)" của thanh bên phải): trạng thái,
  mức Nhẹ/Mạnh, "Làm nét ô này", "Làm nét cả trang" (chỉ ô hệ số > 1.05; nếu mọi ô đã đủ nét
  thì hỏi có làm hết không), thanh tiến trình "Ảnh i/n · %" + Hủy, "Dùng bản làm nét",
  "⇆ So sánh gốc / làm nét", "Xóa cache làm nét". Thanh tiến trình phải hiện TRƯỚC `queue.start`
  (cache hit gọi allDone ngay).
- **Canvas**: ô đang chờ/chạy có lớp phủ "✨ Đang làm nét xx%" (`set_busy/mark_busy/clear_busy`).
  **So sánh** (`set_compare`, tín hiệu `compareChanged`): `_render` vẽ `_compose_view` 2 lần vào
  2 nửa — trái ảnh gốc (`_orig_imgs`), phải ảnh đang dùng; nhãn "ẢNH GỐC"/"LÀM NÉT AI". Dùng cả khi
  xem cả tờ lẫn phóng to ô. `_widget_to_frame` dời click nửa trái sang nửa phải → kéo/zoom ở bên
  nào cũng chỉnh cùng ô. Esc: thoát phóng to trước, rồi thoát so sánh.
- **Tốc độ đo được** (GTX 1650 4GB): ảnh 700px ≈ 8 s, 1000px ≈ 18 s (gồm ~3 s nạp model);
  RTX 3050 ước nhanh 2–3 lần.

## Kiểm tra & cài cập nhật (GitHub Releases)

- **Phiên bản**: `constants.APP_VERSION` (vd "1.5.0"); hiện trên nút góc phải cửa sổ chính.
- **Nguồn**: `https://api.github.com/repos/<UPDATE_REPO>/releases/latest` (repo phải công khai,
  không cần token). Có bản mới khi `parse_version(tag) > APP_VERSION` và release có asset
  `PhotoboothComposer*.zip`.
- **Khi nào kiểm tra**: tự động 3 s sau khi mở app (ngầm, lỗi mạng thì im lặng) + nút
  "Kiểm tra cập nhật" (báo lỗi/đã mới nhất). Có bản mới → nút đổi xanh "⬆ Có bản mới vX" và
  mở hộp thoại với ghi chú phát hành.
- **Cập nhật ngay** (chỉ khi chạy từ exe): tải zip vào `_update_tmp/` (tiến độ, Hủy được) →
  giải nén → `frames/` chỉ thêm file chưa có → `frames_meta.json`/`frames_cache.json` chỉ thêm
  khóa chưa có (vùng đã chỉnh trên máy giữ nguyên) → chép `tools/realesrgan/` nếu chưa có →
  đổi tên exe đang chạy thành `.old`, chép exe mới vào đúng tên cũ (giữ shortcut) → chạy lại
  (env `PYINSTALLER_RESET_ENVIRONMENT=1`) và thoát. Lần mở sau xóa `.old` + `_update_tmp/`.
- **Gói phát hành** (`release.py`): zip `PhotoboothComposer_v<ver>.zip` gồm thư mục
  `PhotoboothComposer/` chứa `PhotoboothComposer.exe`, `frames/`, `frames_meta.json`,
  `frames_cache.json`, `tools/realesrgan/`, `HUONG_DAN.txt`. Máy mới: tải zip từ trang Releases,
  giải nén, chạy exe. `a4_presets.json` (preset kích thước A4 của từng máy) KHÔNG nằm trong gói
  và cập nhật không đụng tới → preset được giữ nguyên.

## Preview Performance

Interactive previews are intentionally lower resolution than export output.
Frame-less A4 sheets render editor previews and overview thumbnails directly at
display size via `compose_canvas_scaled()`, while PNG/JPG/PDF export still uses
full A4 300-DPI rendering. Source photos for frame-less A4 are decoded with
bounded dimensions based on the target slot size, so very large PNG/JPG files do
not exceed Qt allocation limits while still retaining print detail. The canvas
also loads bounded-size preview images for editing.

- `models.slot_decode_dim(item, idx, render_scale)`: cạnh dài cần giải mã tính từ kích thước
  ảnh đọc ở header (`frame_utils.image_header_size`, có xoay EXIF, có cache) × cover-fit × zoom
  × 1.5, trần `A4_DECODE_HARD_MAX` (5000 px) và không vượt ảnh gốc. `slot_print_factor` tính cả
  trần này → panel làm nét báo đúng độ phóng khi in.
- `StripCanvas._preview_dim(idx)`: tờ A4 nạp ảnh xem trước theo tỉ lệ ô trên tờ (400–1200 px),
  strip PTB 1800 px; tờ A4 không cấp phát ảnh nền trắng full-size.
- `trim_transparent_padding` tìm vùng ảnh bằng Pillow `getbbox` (không duyệt từng pixel);
  cache ảnh đã chỉnh màu giới hạn cả số lượng lẫn dung lượng (200 MB).
