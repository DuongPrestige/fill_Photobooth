# Photobooth Frame Composer — Hướng dẫn

## ⭐ Dùng ngay (không cần cài Python)

Chỉ cần **double-click `PhotoboothComposer.exe`** để mở ứng dụng.

**Quan trọng:** File `.exe` phải nằm **cùng thư mục** với:
- `frames/` — chứa các khung PNG
- `output/` — nơi lưu ảnh xuất ra (tự tạo nếu chưa có)

Muốn mang sang máy khác: copy cả thư mục `D:\FILL_PTB` (kèm `.exe` và `frames/`).
Không cần cài Python trên máy đó.

**Thêm khung mới:** bỏ file PNG vào `frames/` rồi mở lại app.

> Khi sửa code và muốn tạo lại `.exe`: chạy `build.bat`.

---

## Chạy bằng Python (cho lập trình viên)

### Cài đặt lần đầu

### Bước 1 — Cài Python (nếu chưa có)
1. Vào https://www.python.org/downloads/ và tải Python 3.10 trở lên
2. Khi cài, **tick "Add Python to PATH"** (quan trọng!)
3. Mở lại terminal và kiểm tra: `python --version`

### Bước 2 — Cài thư viện
```
pip install PyQt5 Pillow
```

### Bước 3 — Thêm khung ảnh
Đặt 50 file PNG khung vào thư mục `frames/`.  
*(Tên file tùy ý, miễn là `.png`)*

**Tạo khung mẫu để test:**
```
python create_sample_frames.py
```

### Bước 4 — Chạy app
```
python app.py
```
Hoặc double-click `run.bat`

---

## Hai chế độ

App có 2 chế độ, chọn bằng 2 nút ở trên cùng:

### 📷 Ghép từng PTB (1 photobooth)
1. Chọn 1 khung bên trái → canvas hiện 4 ô trống (viền vàng).
2. Bấm **"Tải 4 ảnh"** → chọn 4 ảnh (theo thứ tự). Ảnh tự lấp đầy + cắt vừa từng ô.
3. Bấm vào một ô để chọn → **kéo** để di chuyển, **Ctrl+lăn chuột** hoặc slider Zoom để
   phóng to/thu nhỏ, **"Đổi ảnh ô này"** để thay riêng 1 ô, **"↺ Reset ô"** để về mặc định.
4. Chọn **PNG/JPG** → **"Xuất ảnh"**.

### 🗂 Ghép nhiều PTB (hàng loạt)
1. **Chọn nhiều khung** (bấm để tích chọn — hệ thống sẽ xoay vòng lần lượt cho mỗi PTB).
2. **"➕ Thêm ảnh"** → ném 50–100 ảnh vào. Thứ tự chọn = thứ tự ghép (cứ 4 ảnh = 1 PTB).
   Dùng **↑ ↓** để sửa thứ tự, **Xoá ảnh** để bỏ.
3. **"Tạo PTB →"** → app tự tạo các PTB và hiện **lưới tổng quan**.
4. PTB nào **viền vàng** = còn ô trống (nhóm cuối thiếu ảnh). Bấm vào 1 PTB để **chỉnh sửa**
   (giao diện giống chế độ trên), xong bấm **"← Về tổng quan"**.
5. Chọn **PNG/JPG** → **"💾 Xuất tất cả"** → chọn thư mục → xuất `PTB_001`, `PTB_002`...

---

## Cấu trúc khung ảnh (frames/)

- Khung là **PNG có 4 ô trong suốt (transparent)** xếp dọc — ảnh hiện qua các ô đó.
- Khung được vẽ **đè lên trên** ảnh; viền/logo che phần ảnh thừa.
- App **tự dò** số ô trong suốt của mỗi khung (cần ≥2 ô). Khung không hợp lệ sẽ bị cảnh báo.
- Khung mẫu thật của bạn: **880×2650px, 4 ô ~768×563px**.

---

## Cấu trúc thư mục

```
FILL_PTB/
├── app.py                 ← Giao diện (2 chế độ)
├── frame_utils.py         ← Dò ô trong suốt + ghép ảnh
├── run.bat                ← Click để chạy
├── requirements.txt
├── frames/                ← Khung PNG (strip 4 ô)
├── output/                ← Ảnh xuất ra
└── samples_old/           ← Khung mẫu cũ (đã chuyển ra khỏi frames/)
```
