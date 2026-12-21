"""
release.py — Đóng gói & phát hành PhotoboothComposer lên GitHub Releases.

    python release.py                # build exe + tạo zip + (nếu có gh) tạo release
    python release.py --no-build     # dùng lại dist/PhotoboothComposer.exe đã build
    python release.py --notes "..."  # ghi chú phát hành (mặc định: các commit từ tag trước)

Trước khi chạy: tăng APP_VERSION trong constants.py và commit + push code.
Kết quả: dist/PhotoboothComposer_v<ver>.zip gồm
    PhotoboothComposer.exe, frames/, frames_meta.json, frames_cache.json,
    tools/realesrgan/ (nếu có), HUONG_DAN.txt
rồi `gh release create v<ver>` đính kèm zip. App trên các máy (updater.py) đọc release
mới nhất này để tự cập nhật. Không có gh → in hướng dẫn tải zip lên GitHub bằng tay.
"""
import argparse
import os
import shutil
import subprocess
import sys
import zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
from constants import APP_VERSION, APP_EXE_NAME, UPDATE_REPO  # noqa: E402

DIST = os.path.join(ROOT, "dist")
TAG = f"v{APP_VERSION}"
ZIP_NAME = f"PhotoboothComposer_v{APP_VERSION}.zip"

_README = f"""Photobooth Composer v{APP_VERSION}

1. Giải nén TOÀN BỘ thư mục này ra ổ đĩa (vd D:\\PhotoboothComposer). Không chạy trong file zip.
2. Mở {APP_EXE_NAME}. Nếu Windows cảnh báo SmartScreen: bấm "More info" -> "Run anyway".
3. Lần sau có bản mới: phần mềm tự báo, bấm "Cập nhật ngay" (hoặc nút "Kiểm tra cập nhật").
   Khung, vùng khung đã chỉnh và preset kích thước ảnh A4 (a4_presets.json) được giữ nguyên.

Giữ nguyên cấu trúc: exe, frames\\, frames_meta.json, tools\\ phải nằm cùng một thư mục.
Làm nét AI cần card đồ họa hỗ trợ Vulkan.
"""


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    print("›", " ".join(cmd))
    return subprocess.run(cmd, cwd=ROOT, **kw)


def build_exe():
    if run([sys.executable, "-m", "PyInstaller", "--version"],
           capture_output=True).returncode != 0:
        run([sys.executable, "-m", "pip", "install", "pyinstaller", "--quiet"], check=True)
    run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--onefile", "--windowed",
         "--name", "PhotoboothComposer",
         "--distpath", DIST, "--workpath", os.path.join(ROOT, "build"),
         "--specpath", os.path.join(ROOT, "build"),
         os.path.join(ROOT, "main.py")], check=True)


def make_zip() -> str:
    exe = os.path.join(DIST, "PhotoboothComposer.exe")
    if not os.path.isfile(exe):
        sys.exit("[LỖI] Chưa có dist/PhotoboothComposer.exe — chạy lại không kèm --no-build.")
    zip_path = os.path.join(DIST, ZIP_NAME)
    top = "PhotoboothComposer"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.write(exe, f"{top}/{APP_EXE_NAME}")
        z.writestr(f"{top}/HUONG_DAN.txt", _README.replace("\n", "\r\n"))
        for name in ("frames_meta.json", "frames_cache.json"):
            p = os.path.join(ROOT, name)
            if os.path.isfile(p):
                z.write(p, f"{top}/{name}")
        for sub in ("frames", os.path.join("tools", "realesrgan")):
            base = os.path.join(ROOT, sub)
            if not os.path.isdir(base):
                print(f"  (bỏ qua {sub}: không có)")
                continue
            for dirpath, _, files in os.walk(base):
                for f in files:
                    full = os.path.join(dirpath, f)
                    rel = os.path.relpath(full, ROOT).replace(os.sep, "/")
                    z.write(full, f"{top}/{rel}")
    print(f"✔ Đã tạo {zip_path} ({os.path.getsize(zip_path) / 1024 / 1024:.0f} MB)")
    return zip_path


def default_notes() -> str:
    prev = run(["git", "describe", "--tags", "--abbrev=0"], capture_output=True, text=True)
    rng = f"{prev.stdout.strip()}..HEAD" if prev.returncode == 0 else "-10"
    log = run(["git", "log", rng, "--format=- %s"], capture_output=True, text=True,
              encoding="utf-8")
    return log.stdout.strip() or f"Phát hành {TAG}"


def publish(zip_path: str, notes: str):
    if shutil.which("gh") is None:
        print(f"""
[!] Chưa cài GitHub CLI (gh) nên chưa tự đăng được. Làm bằng tay:
    1. Mở https://github.com/{UPDATE_REPO}/releases/new
    2. Tag: {TAG}   Title: Photobooth Composer {TAG}
    3. Kéo thả file {zip_path} vào ô đính kèm, bấm "Publish release".
    (Hoặc cài gh: winget install GitHub.cli → gh auth login → chạy lại release.py --no-build)""")
        return
    run(["gh", "release", "create", TAG, zip_path, "-R", UPDATE_REPO,
         "--title", f"Photobooth Composer {TAG}", "--notes", notes], check=True)
    print(f"✔ Đã phát hành {TAG}: https://github.com/{UPDATE_REPO}/releases/tag/{TAG}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")    # in tiếng Việt cả khi console là cp1252
    ap =argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-build", action="store_true", help="không build lại exe")
    ap.add_argument("--no-publish", action="store_true", help="chỉ tạo zip, không đăng")
    ap.add_argument("--notes", help="ghi chú phát hành")
    a = ap.parse_args()
    print(f"== Phát hành {TAG} ==")
    if not a.no_build:
        build_exe()
    zip_path = make_zip()
    if not a.no_publish:
        publish(zip_path, a.notes or default_notes())


if __name__ == "__main__":
    main()
