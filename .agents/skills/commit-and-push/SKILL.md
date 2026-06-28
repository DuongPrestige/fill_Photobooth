---
name: commit-and-push
description: Quy trình commit và push code cho dự án Fill Photobooth. Dùng MỖI khi người dùng yêu cầu commit, push, hoặc lưu lại thay đổi lên GitHub. Bắt buộc viết commit message rõ ràng (nội dung chỉnh sửa / chức năng mới) và cập nhật CLAUDE.md trước khi commit.
---

# Commit & Push — Fill Photobooth

## Khi nào dùng skill này

Kích hoạt khi người dùng nói: "commit", "push", "lưu code", "đẩy lên git/GitHub",
"save changes", hoặc bất kỳ yêu cầu nào nhằm ghi lại thay đổi vào lịch sử git.

## Hai quy tắc bắt buộc (KHÔNG được bỏ qua)

1. **Commit message phải rõ ràng** — mô tả *nội dung chỉnh sửa*, *chức năng mới*, hoặc
   nội dung liên quan. Không dùng message chung chung ("update", "fix", "wip", "changes").
2. **Luôn cập nhật `CLAUDE.md` trước khi commit** — ghi lại các thay đổi mới, quy tắc mới,
   hoặc nội dung liên quan để người maintain/phát triển sau dễ nắm bắt. CLAUDE.md phải nằm
   *trong cùng commit* với thay đổi code mà nó mô tả.

## Vị trí repo

- Git repo nằm ở: `d:/Fill_Photobooth/fill_Photobooth` (KHÔNG phải `d:/Fill_Photobooth`).
- Remote: `origin` → GitHub, branch chính: `main`.
- Mọi lệnh git phải chạy với working dir là `fill_Photobooth/` (dùng `cd` trong lệnh ghép
  hoặc đường dẫn tuyệt đối).

## Quy trình từng bước

### 1. Khảo sát thay đổi
```
git -C d:/Fill_Photobooth/fill_Photobooth status -s
git -C d:/Fill_Photobooth/fill_Photobooth diff --stat
```
Đọc kỹ diff để hiểu *thực sự* đã đổi gì — commit message và CLAUDE.md viết dựa trên diff,
không dựa trên trí nhớ.

### 2. Cập nhật CLAUDE.md (BẮT BUỘC)
- Mở `fill_Photobooth/CLAUDE.md`.
- Thêm/cập nhật mục mô tả: chức năng mới, thay đổi hành vi, quy tắc/invariant mới,
  state/signal mới, schema thay đổi (vd `frames_meta.json`), phím tắt mới, v.v.
- Cập nhật cả phần spec liên quan (file map, import graph, bảng quy tắc) nếu bị ảnh hưởng.
- Nếu thay đổi thuần cosmetic/không ảnh hưởng kiến trúc hay hành vi → vẫn rà soát, nhưng
  có thể không cần sửa CLAUDE.md; nêu rõ lý do cho người dùng.

### 3. Stage
```
git -C d:/Fill_Photobooth/fill_Photobooth add -A
```
Bao gồm cả file đã xóa (vd frame PNG bị xóa) và CLAUDE.md.

### 4. Commit với message có cấu trúc
Dùng heredoc để viết message nhiều dòng:
```
git -C d:/Fill_Photobooth/fill_Photobooth commit -m "$(cat <<'EOF'
<type>: <tóm tắt 1 dòng, tiếng Việt, ≤ ~72 ký tự>

- <thay đổi/chức năng cụ thể 1>
- <thay đổi/chức năng cụ thể 2>
- Cập nhật CLAUDE.md: <ghi rõ đã thêm/sửa mục gì>
EOF
)"
```

**`<type>`** chọn theo bản chất thay đổi:
- `feat` — chức năng mới (vd viewport zoom, bộ lọc layout)
- `fix` — sửa lỗi
- `refactor` — tổ chức lại code, không đổi hành vi
- `docs` — chỉ tài liệu (CLAUDE.md, skill)
- `style` — UI/QSS/format thuần
- `chore` — cấu hình, dọn dẹp, cache

**Quy ước nội dung:**
- Dòng đầu: tóm tắt ngắn, tiếng Việt, thì hiện tại ("thêm", "sửa", "đổi"), không dấu chấm cuối.
- Thân: gạch đầu dòng từng thay đổi đáng kể. Luôn có 1 dòng ghi rõ đã cập nhật CLAUDE.md gì.
- Nêu *vì sao* nếu thay đổi không hiển nhiên.

### 5. Push
```
git -C d:/Fill_Photobooth/fill_Photobooth push origin main
```
Nếu bị từ chối (remote đi trước): `git pull --rebase origin main` rồi push lại; báo người
dùng nếu có conflict cần xử lý.

### 6. Xác nhận
Báo lại hash commit ngắn + tóm tắt cho người dùng:
```
git -C d:/Fill_Photobooth/fill_Photobooth log -1 --oneline
```

## Ví dụ commit message tốt

```
feat: thêm viewport zoom và bộ lọc layout cho khung

- StripCanvas/RegionEditorCanvas: zoom khung nhìn bằng Ctrl+Lăn (zoom vào cursor),
  Space+Kéo để pan, Ctrl+Space để fit
- models.py: thêm LAYOUTS + get/set/guess_layout, schema frames_meta.json có field "layout"
- FrameGallery: chip lọc theo loại khung (1×3/1×4/2×2/2×3); FrameManager thêm "Tự đoán"
- Giảm _EXPAND_FRAC 0.10 → 0.05 và reset toàn bộ vùng auto-detect
- Cập nhật CLAUDE.md: spec viewport zoom, layout classification, signal layoutChanged
```

## Ví dụ message XẤU (không dùng)

- `update` / `fix bug` / `changes` / `wip` — không nói được đã đổi gì
- Commit code nhưng quên cập nhật CLAUDE.md
- Gộp nhiều thay đổi không liên quan vào 1 commit với message mơ hồ

## Lưu ý / cạm bẫy

- **Chạy sai thư mục**: nếu quên `-C .../fill_Photobooth`, git sẽ báo "not a git repository"
  ở `d:/Fill_Photobooth`. Luôn trỏ đúng repo.
- **Không skip hook / không `--no-verify`** trừ khi người dùng yêu cầu rõ.
- **File dữ liệu**: `frames_meta.json`, frame PNG có thể thay đổi khi test — chỉ commit khi
  đó là thay đổi có chủ đích, hỏi người dùng nếu không chắc.
- **Không commit khi chưa cập nhật CLAUDE.md** cho thay đổi có ý nghĩa về kiến trúc/hành vi.
