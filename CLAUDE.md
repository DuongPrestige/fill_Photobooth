# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 👉 Đọc [AGENTS.md](AGENTS.md) trước — đó là source of truth

Toàn bộ hướng dẫn dự án (tổng quan, commands, dependencies, và bảng trỏ tới các tài liệu
chi tiết) nằm ở **[AGENTS.md](AGENTS.md)**. File này cố tình giữ ngắn để mọi AI coding agent
dùng chung một nguồn duy nhất.

Tài liệu chi tiết (liên kết từ AGENTS.md):
- **[ARCHITECTURE.md](ARCHITECTURE.md)** — layer separation, file map, import graph
- **[SPEC.md](SPEC.md)** — cách hoạt động chi tiết từng chức năng
- **[RULES.md](RULES.md)** — quy tắc bắt buộc + hướng dẫn mở rộng (đọc "Quy tắc SỐ 1" trước khi viết code)

## Riêng cho Claude Code

- **Skill `commit-and-push`** (`.agents/skills/commit-and-push/SKILL.md`): khi user yêu cầu
  commit/push, tuân theo skill này — commit message rõ ràng + cập nhật đúng file tài liệu
  (AGENTS.md / ARCHITECTURE / SPEC / RULES tùy nội dung) trong cùng commit.
- Khi cập nhật hướng dẫn dự án: sửa **AGENTS.md** (source of truth) và/hoặc file `.md`
  chuyên biệt — KHÔNG nhân đôi nội dung vào CLAUDE.md.
