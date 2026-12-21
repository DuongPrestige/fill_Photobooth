# AGENTS.md

> **Source of truth** cho mọi AI coding agent (Claude Code, Cursor, Copilot, Aider, …)
> làm việc trong repo này. Các file hướng dẫn khác (vd `CLAUDE.md`) chỉ trỏ về đây.
> Khi cập nhật hướng dẫn dự án, sửa **file này** + các file `.md` chuyên biệt bên dưới.

## Project Overview

**Fill Photobooth** — ứng dụng desktop PyQt6 ghép ảnh vào khung photobooth strip. Người dùng chọn frame PNG có các ô trong suốt, đưa ảnh vào từng ô, chỉnh zoom/pan, xuất PNG/JPG.

4 chế độ: **Ghép từng PTB** (SingleMode) · **Ghép nhiều PTB** (BatchMode) · **Quản lý khung**
(FrameManager) · **Ghép ảnh bo góc** (A4PhotoMode — ghép ảnh lên tờ A4 trắng để in).
Mở app: cửa sổ phóng to toàn màn hình (`main.py` → `showMaximized`) và vào thẳng tab **Ghép ảnh bo góc**.

Chỉnh ảnh trong ô: zoom/xoay/độ sáng/bão hòa + **làm nét AI chạy local** (Real-ESRGAN, GPU qua
Vulkan) — làm nét từng ô hoặc cả trang, có tiến trình và so sánh gốc/làm nét chia đôi.

**Ghép ảnh bo góc**: bố cục tờ A4 tùy chỉnh (hàng × cột, kích thước ảnh mm, khe, lề; 3×3 chuẩn,
3×3 sát nhau, 1 ảnh full A4 / tràn lề) + lưu preset riêng từng máy (`a4_presets.json`, KHÔNG
nằm trong git / gói phát hành); tờ trắng; đổi bố cục các tờ đã tạo (không mất ảnh, hoàn tác được).

**Đưa ảnh vào app**: kéo thả file / thư mục từ Explorer hoặc dán (Ctrl+V: file đã copy hoặc ảnh
chụp màn hình) vào danh sách ảnh (Ghép nhiều PTB, Ghép ảnh bo góc) và thẳng vào ô ảnh của mọi
editor; kéo từ dải ảnh cạnh tờ A4; Alt+kéo để đổi chỗ 2 ô.

---

## 📚 Tài liệu (đọc theo nhu cầu)

| File | Nội dung | Khi nào đọc |
|---|---|---|
| **[ARCHITECTURE.md](ARCHITECTURE.md)** | Layer separation, file map, import graph | Hiểu cấu trúc dự án, file nào làm gì |
| **[SPEC.md](SPEC.md)** | Cách hoạt động chi tiết từng chức năng (data model, zoom, layout, compositing, gallery perf, output…) | Sửa/đào sâu một chức năng cụ thể |
| **[RULES.md](RULES.md)** | Quy tắc bắt buộc + hướng dẫn mở rộng (thêm mode/shape/layout…) | Trước khi viết code mới |
| **[CONTEXT.md](CONTEXT.md)** | Context cục bộ các module lõi non-UI (constants/shapes/frame_utils/models/sheet_layout) | Khi sửa code ở thư mục gốc |
| **[ui/CONTEXT.md](ui/CONTEXT.md)** | Context cục bộ tầng GUI (vai trò từng file `ui/`, cạm bẫy) | Khi sửa code trong `ui/` |

> 💡 **CONTEXT.md** đặt ngay trong thư mục để nắm nhanh "file nào làm gì, sửa ở đâu, cạm bẫy gì"
> mà không cần đọc hết SPEC. Mỗi thư mục code có một CONTEXT.md riêng.

> ⚠️ **Quy tắc quan trọng nhất** ([RULES.md](RULES.md) — "Quy tắc SỐ 1"): trước khi viết code,
> **kiểm tra code hiện có và tái sử dụng tối đa** (hàm trong `ui/helpers.py`, mixin trong
> `ui/region_edit.py` + `ui/viewport_zoom.py`, widget trong `ui/batch_widgets.py`, nhận ảnh
> kéo thả/dán qua `ui/file_drop.py`, API trong `models.py`/`frame_utils.py`/`shapes.py`/`sheet_layout.py`).
> Logic lặp ≥2 nơi PHẢI tách thành hàm/lớp/mixin dùng chung. KHÔNG copy-paste.

---

## Commands

```bash
# Cài thư viện lần đầu
pip install -r requirements.txt

# Chạy ứng dụng
python main.py

# Build thành .exe (cần PyInstaller)
build.bat
# Mỗi lần build tạo file version mới ở thư mục gốc, ví dụ PhotoboothComposer_v1.1.exe, v1.2...

# Phát hành bản mới cho các máy (tự cập nhật): tăng APP_VERSION trong constants.py,
# commit + push, rồi:
release.bat            # = python release.py: build exe + zip (exe, frames, tools) + gh release create
python release.py --no-publish   # chỉ tạo dist/PhotoboothComposer_v<ver>.zip

# Tạo 50 frame mẫu để test
python create_sample_frames.py
```

### Cài engine làm nét AI (một lần, KHÔNG nằm trong git)

Tải gói chính thức `realesrgan-ncnn-vulkan-20220424-windows.zip` từ
<https://github.com/xinntao/Real-ESRGAN/releases/tag/v0.2.5.0>, chép vào
`tools/realesrgan/` **cạnh `main.py` / cạnh file exe**:

```
tools/realesrgan/realesrgan-ncnn-vulkan.exe
tools/realesrgan/vcomp140.dll
tools/realesrgan/models/realesrgan-x4plus.bin
tools/realesrgan/models/realesrgan-x4plus.param
```

Cần card đồ họa hỗ trợ Vulkan + driver mới (đã chạy tốt GTX 1650 / RTX 3050). Thiếu thư mục
này app vẫn chạy, chỉ tắt chức năng làm nét. Ảnh đã làm nét lưu ở `cache/enhanced/` (≤ 2 GB).
Khi phát hành exe: copy kèm thư mục `tools/` cạnh exe.

### Phát hành & tự cập nhật

Bản phát hành là file zip đính kèm GitHub Release `v<APP_VERSION>` của repo công khai
`DuongPrestige/fill_Photobooth`. Máy mới: tải zip ở trang Releases → giải nén → chạy exe.
Máy đã cài: app tự kiểm tra khi mở và có nút "Kiểm tra cập nhật" (chi tiết: SPEC.md).
Đăng release tự động cần GitHub CLI (`winget install GitHub.cli` → `gh auth login`); không có
thì `release.py` in hướng dẫn tải zip lên trang Releases bằng tay.

Không có test suite hay linter. Mọi thay đổi phải `python main.py` để kiểm tra thủ công
(có thể kiểm tra nhanh không giao diện bằng script với `QT_QPA_PLATFORM=offscreen`).

> ⚠ Kéo thả từ Explorer KHÔNG hoạt động khi app chạy bằng quyền Administrator (Windows chặn);
> app tự hiện cảnh báo ở danh sách ảnh trong trường hợp đó.

> Lưu ý môi trường: git repo nằm ở thư mục này (`fill_Photobooth/`). Trên Windows, dùng
> PowerShell hoặc Git Bash; đường dẫn có dấu cách (vd `1x4 (3).png`) cần đặt trong nháy.

---

## Dependencies

```
PyQt6 >= 6.4.0    # GUI + image compositing (QImage, QPainter)
Pillow >= 9.0.0   # Chỉnh màu ảnh (adjust_photo) + cắt viền trong suốt (trim_transparent_padding) + create_sample_frames.py
```

App chính (`main.py` + `ui/` + `models.py` + `frame_utils.py`) dùng **PyQt6**, và **Pillow** (BẮT BUỘC,
đã đóng gói trong exe) cho chỉnh độ bão hòa/độ sáng ảnh (`frame_utils.adjust_photo`) và tìm khung
phần ảnh thật khi cắt viền trong suốt (`frame_utils._opaque_bbox` ← `trim_transparent_padding`,
dùng mỗi lần mở ảnh PNG có alpha) — import lười bên trong hàm.
Làm nét AI dùng chương trình ngoài **Real-ESRGAN ncnn-vulkan** (BSD-3, xem mục cài engine ở trên),
gọi qua `QProcess` — không thêm thư viện Python.
