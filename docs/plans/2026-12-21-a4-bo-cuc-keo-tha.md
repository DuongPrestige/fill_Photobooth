# Plan — "Ghép ảnh bo góc": bố cục tờ A4 + preset, tờ trắng, kéo thả & dán ảnh

Branch: `feature/a4-bo-cuc-keo-tha` · Ngày: 2026-12-21

## Quyết định của người dùng
- Ảnh vào ô: **kéo thả** (từ Explorer + từ dải ảnh đã nhập cạnh tờ) **và dán (Ctrl+V)**
  (file đã copy hoặc ảnh trong clipboard).
- Các câu hỏi khác theo mặc định đề xuất:
  1. Kích thước: giai đoạn này mọi ảnh trong tờ cùng cỡ (chỉnh từng ô riêng để sau).
  2. Đổi bố cục làm số ô thay đổi → dồn ảnh theo thứ tự, không mất ảnh, giữ tờ trắng.
  3. "3×3 sát nhau" giữ cỡ 58.6×88.6, căn giữa.
  4. "1 ảnh full A4": có cả preset lề 6 mm (mặc định) và tràn lề.
  5. (đã chốt ở trên)
  6. Thả/dán vào ô đã có ảnh → thay ảnh, giữ độ sáng/bão hòa, đặt lại khung cắt + góc xoay.
  7. Kéo thả chỉ cho ẢNH: A4 + Ghép nhiều PTB + mọi trang sửa ảnh (StripEditor).
  8. Bấm "Tạo tờ A4" khi đã có tờ → hỏi Tạo lại / Thêm vào cuối / Hủy.
  9. Preset lưu trên từng máy (không đi theo bản cập nhật), mm 1 chữ số, A4 dọc, 300 DPI,
     cho phép nhập trùng ảnh, hỏi bỏ qua tờ trắng khi xuất.

## Giai đoạn
### 0. Nền tảng + sửa lỗi sẵn có
- `constants`: `IMAGE_EXTS`, `IMAGE_FILE_FILTER` (thay 4 chuỗi lọc viết tay), `A4_PRESETS_FILE`,
  `PASTE_DIR`, `A4_DECODE_HARD_MAX`.
- `frame_utils`: `read_json`/`write_json_atomic` (dùng chung cho cache, meta, preset),
  `trim_transparent_padding` bằng Pillow, `cover_base`/`clamp_transform` (gom công thức
  cover-fit đang lặp 3 nơi), `image_header_size`, `set_print_dpi`.
- `enhance_runner`: job lưu đường dẫn ảnh lúc xếp hàng → bỏ kết quả nếu ảnh trong ô đã đổi.
- PDF: `pdf_export.open_a4_pdf()` dùng chung; chỉ `newPage()` ngay trước khi vẽ trang.
- Ảnh xuất PNG/JPG ghi đúng 300 DPI.
- `StripCanvas.load_item` không cấp phát ảnh trắng 35 MB chỉ để lấy kích thước.
- Xóa 3 class chết trong `batch_mode.py`.

### 1. Lõi bố cục `sheet_layout.py`
- `SheetSpec` (hàng, cột, rộng/cao ảnh, khe, lề hoặc tự căn giữa) + preset có sẵn
  (3×3 chuẩn, 3×3 sát nhau, 1 ảnh full lề 6 mm, 1 ảnh tràn lề).
- Đổi mm→px theo từng mép ô (không hở vệt trắng khi sát nhau); 3×3 mặc định giữ đúng pixel cũ.
- `validate_spec` (lỗi chặn / cảnh báo), `spec_signature` (nhóm tờ cùng bố cục).
- Kho preset `a4_presets.json` (ghi an toàn, báo lỗi, `.bak` khi file hỏng, nhớ bố cục dùng lần cuối).
- `PtbItem.sheet_spec`; `new_a4_photo_item(spec)`; giải mã ảnh theo đúng kích thước ô
  (ảnh full A4 không bị mờ).

### 2. Tờ A4 trắng (yêu cầu 2)
- Nút "➕ Thêm tờ trắng" (trang tổng quan + trang nhập ảnh), chọn loại = danh sách bố cục.
- Thêm vào cuối, mở trang sửa ngay; tờ 1 ô tự chọn ô.
- "📂 Thêm ảnh vào ô trống" (chọn nhiều ảnh), double-click ô trống để chọn ảnh.
- Ô xem trước vẽ viền ô trống + nhãn "A4 n · 3×3 · 7/9".
- Xuất: hỏi bỏ qua tờ trắng, đánh số liền mạch.

### 3. Cài đặt kích thước + preset (yêu cầu 1)
- `ui/a4_layout_dialog.py`: form + xem trước trực tiếp + kiểm tra hợp lệ + CRUD preset.
- Phạm vi: "Tờ này" / "Các tờ cùng bố cục" + "Dùng làm mặc định cho tờ mới".
- Áp dụng: giữ ảnh và chỉnh sửa; dời ảnh theo tỉ lệ khi đổi cỡ ô; dồn ảnh khi số ô đổi
  (di chuyển nguyên Slot) trong từng cụm tờ liền nhau; tờ trắng giữ nguyên và ngắt cụm; hoàn tác
  1 bước (chỉ các tờ trong phạm vi; mất khi sửa ảnh / khung cắt sau đó).

### 4. Kéo thả / dán để nhập ảnh (yêu cầu 3a)
- `ui/file_drop.py` (bộ lọc thả file + đọc clipboard), `models.collect_image_paths`.
- `PhotoPool` dùng chung cho A4 + Ghép nhiều PTB (gom code nhập ảnh đang lặp).
- Thả thư mục (không quét con), sắp xếp tên tự nhiên, báo file không hỗ trợ.

### 5. Kéo thả / dán vào ô (yêu cầu 3b)
- `StripCanvas`: nhận thả, tô sáng ô đích, phóng to 1 ô → thả vào ô đó; Alt+kéo đổi chỗ 2 ô.
- `StripEditor`: `assign_paths` dùng chung (thả, dán, "Đổi ảnh"), Ctrl+V vào ô đang chọn,
  thông báo ảnh dư.
- Dải ảnh đã nhập (`PhotoTray`) bên trái trang sửa tờ A4: kéo vào ô, double-click = đặt vào ô đang chọn.
  (Phản hồi khi dùng thử: dải 150px quá hẹp → dải rộng ≈ nửa chiều cao, luôn 4 ảnh / hàng, kéo mép
  phóng to / thu nhỏ ảnh qua `QSplitter`; thumbnail 300px, ô vuông giữ tỉ lệ để ảnh dọc/ngang không bị
  cắt / tràn.)
- Thả lên ô xem trước ở trang tổng quan → điền ô trống của tờ đó; thả ra nền → tạo tờ mới.

### 6. Tài liệu + kiểm thử
- Cập nhật AGENTS/ARCHITECTURE/SPEC/RULES/CONTEXT/ui/CONTEXT, `.gitignore`, README trong zip.
- Kiểm thử offscreen (script tạm ngoài repo) + review nhiều agent.
- Sửa theo review: dải ảnh chỉ sao chép khi kéo; kho preset đọc lại trước khi ghi + không ghi đè file
  bị khóa; JSON hỏng → `.bak` không đè; undo chỉ phạm vi + xóa khi chỉnh khung cắt; Enter không đóng
  hộp thoại; dùng phần ảnh thật (cắt viền trong suốt) để tính độ nét; hàng đợi làm nét bỏ trùng theo
  (ô, ảnh); gom `export_numbered` / `make_sheets` / `overflow_slots` dùng chung.

## Ngoài phạm vi (để sau)
- Chỉnh kích thước riêng từng ô (mm), dấu cắt (crop marks), A4 ngang, lưu/mở phiên làm việc.
