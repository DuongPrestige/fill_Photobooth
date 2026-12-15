"""
updater.py — Kiểm tra & cài bản cập nhật từ GitHub Releases. Logic thuần, KHÔNG UI.

Gói phát hành = file zip `PhotoboothComposer_v<ver>.zip` đính kèm release tag `v<ver>`
(tạo bằng `release.py`), bên trong:
    PhotoboothComposer.exe, frames/, frames_meta.json, frames_cache.json, tools/realesrgan/

Cài đặt (chỉ khi chạy từ exe):
- exe: đổi tên exe đang chạy → `.old` (Windows cho phép đổi tên file đang chạy), chép exe mới
  vào đúng tên cũ (giữ shortcut), rồi chạy lại. Lần khởi động sau `cleanup_old_files` xóa `.old`.
- frames/: chỉ THÊM khung chưa có; không ghi đè khung máy này đã có.
- frames_meta.json / frames_cache.json: chỉ THÊM mục chưa có; giữ vùng khung máy này đã chỉnh.
- tools/realesrgan/: chép nếu máy chưa có engine.
Hàm tải nhận callback tiến độ để UI (ui/update_dialog.py) chạy trong luồng nền.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile

from constants import BASE, APP_VERSION, UPDATE_REPO, ENHANCE_ENGINE_DIR

_API_LATEST = f"https://api.github.com/repos/{UPDATE_REPO}/releases/latest"
_ASSET_RE = re.compile(r"^PhotoboothComposer.*\.zip$", re.IGNORECASE)
_UA = "PhotoboothComposer-Updater"
_TMP_DIR = os.path.join(BASE, "_update_tmp")


class UpdateError(Exception):
    """Lỗi có thông báo tiếng Việt hiển thị thẳng cho người dùng."""


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def parse_version(text: str) -> tuple[int, ...]:
    """'v1.5.0' / '1.5' → (1, 5, 0). Phần không phải số bị bỏ qua."""
    nums = [int(n) for n in re.findall(r"\d+", text or "")]
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums[:3])


def check_latest(timeout: float = 10) -> dict | None:
    """Đọc release mới nhất. Trả dict {version, tag, notes, url, size, page}
    nếu có bản MỚI HƠN APP_VERSION, ngược lại None. Lỗi mạng → UpdateError."""
    req = urllib.request.Request(_API_LATEST, headers={
        "User-Agent": _UA, "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise UpdateError("Chưa có bản phát hành nào (hoặc kho GitHub đang để riêng tư).")
        raise UpdateError(f"GitHub báo lỗi {e.code}.")
    except Exception:
        raise UpdateError("Không kết nối được GitHub. Kiểm tra mạng rồi thử lại.")

    tag = data.get("tag_name", "")
    if parse_version(tag) <= parse_version(APP_VERSION):
        return None
    asset = next((a for a in data.get("assets", []) if _ASSET_RE.match(a.get("name", ""))), None)
    if asset is None:
        raise UpdateError(f"Bản {tag} chưa đính kèm file zip cài đặt.")
    return {
        "version": tag.lstrip("vV"),
        "tag": tag,
        "notes": data.get("body") or "",
        "url": asset["browser_download_url"],
        "size": asset.get("size", 0),
        "page": data.get("html_url", ""),
    }


def download(url: str, dest: str, on_progress=None, should_cancel=None) -> str:
    """Tải `url` về `dest`. on_progress(done_bytes, total_bytes); should_cancel() → True để dừng."""
    req = urllib.request.Request(url, headers={"User-Agent": _UA})
    part = dest + ".part"
    try:
        with urllib.request.urlopen(req, timeout=30) as r, open(part, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            done = 0
            while True:
                if should_cancel and should_cancel():
                    raise UpdateError("Đã hủy tải.")
                chunk = r.read(256 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if on_progress:
                    on_progress(done, total)
    except UpdateError:
        _silent_remove(part)
        raise
    except Exception:
        _silent_remove(part)
        raise UpdateError("Tải bản cập nhật thất bại. Kiểm tra mạng rồi thử lại.")
    os.replace(part, dest)
    return dest


def download_dir() -> str:
    os.makedirs(_TMP_DIR, exist_ok=True)
    return _TMP_DIR


def install(zip_path: str) -> str:
    """Giải nén + cài gói. Trả đường dẫn exe để chạy lại. Chỉ dùng khi chạy từ exe."""
    if not is_frozen():
        raise UpdateError("Đang chạy từ mã nguồn — hãy dùng git pull thay vì cập nhật tự động.")
    src = os.path.join(_TMP_DIR, "extracted")
    shutil.rmtree(src, ignore_errors=True)
    try:
        with zipfile.ZipFile(zip_path) as z:
            z.extractall(src)
    except Exception:
        raise UpdateError("File cập nhật bị hỏng. Hãy thử tải lại.")
    root = _package_root(src)
    new_exe = next((os.path.join(root, n) for n in os.listdir(root)
                    if n.lower().endswith(".exe")), None)
    if new_exe is None:
        raise UpdateError("Gói cập nhật không có file exe.")

    _merge_frames(os.path.join(root, "frames"), os.path.join(BASE, "frames"))
    for name in ("frames_meta.json", "frames_cache.json"):
        _merge_json(os.path.join(root, name), os.path.join(BASE, name))
    new_engine = os.path.join(root, "tools", "realesrgan")
    if os.path.isdir(new_engine) and not os.path.isdir(ENHANCE_ENGINE_DIR):
        shutil.copytree(new_engine, ENHANCE_ENGINE_DIR)

    cur = sys.executable
    old = cur + ".old"
    _silent_remove(old)
    os.replace(cur, old)                 # file đang chạy: đổi tên được, xóa thì không
    try:
        shutil.copy2(new_exe, cur)
    except Exception:
        os.replace(old, cur)             # trả lại exe cũ nếu chép lỗi
        raise UpdateError("Không ghi được file exe mới (thiếu quyền ghi thư mục?).")
    return cur


def restart(exe_path: str):
    """Chạy exe mới như một tiến trình độc lập (UI tự thoát sau khi gọi)."""
    env = dict(os.environ)
    # PyInstaller onefile: buộc tiến trình con tự giải nén lại, không dùng thư mục tạm của cha
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    env.pop("_MEIPASS2", None)
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
        subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([exe_path], cwd=os.path.dirname(exe_path), env=env,
                     creationflags=flags, close_fds=True)


def cleanup_old_files():
    """Gọi lúc khởi động: xóa exe cũ (.old) và thư mục tạm của lần cập nhật trước."""
    if is_frozen():
        _silent_remove(sys.executable + ".old")
    shutil.rmtree(_TMP_DIR, ignore_errors=True)


# ── nội bộ ───────────────────────────────────────────────────────────────────
def _package_root(src: str) -> str:
    """Zip có thể bọc thêm 1 thư mục ngoài cùng — tìm thư mục chứa exe."""
    entries = os.listdir(src)
    if len(entries) == 1 and os.path.isdir(os.path.join(src, entries[0])):
        return os.path.join(src, entries[0])
    return src


def _merge_frames(src_dir: str, dst_dir: str):
    if not os.path.isdir(src_dir):
        return
    os.makedirs(dst_dir, exist_ok=True)
    for name in os.listdir(src_dir):
        s, d = os.path.join(src_dir, name), os.path.join(dst_dir, name)
        if os.path.isfile(s) and not os.path.exists(d):
            shutil.copy2(s, d)


def _merge_json(src: str, dst: str):
    """Thêm các khóa có trong `src` mà `dst` chưa có (giữ nguyên dữ liệu máy này)."""
    if not os.path.isfile(src):
        return
    try:
        with open(src, "r", encoding="utf-8") as f:
            new = json.load(f)
    except Exception:
        return
    try:
        with open(dst, "r", encoding="utf-8") as f:
            cur = json.load(f)
    except Exception:
        cur = {}
    if not isinstance(new, dict) or not isinstance(cur, dict):
        return
    added = {k: v for k, v in new.items() if k not in cur}
    if not added:
        return
    cur.update(added)
    with open(dst, "w", encoding="utf-8") as f:
        json.dump(cur, f, ensure_ascii=False, indent=2)


def _silent_remove(path: str):
    try:
        os.remove(path)
    except OSError:
        pass
