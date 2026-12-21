"""
file_drop.py — Nhận ảnh từ ngoài vào app: kéo thả file / thư mục (Explorer) và dán (Ctrl+V).

    install_image_drop(widgets, callback)  widget nhận thả file ảnh → callback(paths, n_bỏ_qua)
    paths_from_mime(mime)                  -> (ảnh, số mục bỏ qua)
    mime_has_local_files(mime)             -> bool (kiểm tra nhanh lúc kéo, không quét đĩa)
    paths_from_clipboard()                 -> (ảnh, số mục bỏ qua) — file đã copy, đường dẫn
                                              dạng chữ, hoặc ảnh (lưu PNG vào cache/pasted)
    running_as_admin()                     -> bool (Windows chặn kéo thả từ Explorer vào app
                                              chạy quyền Administrator)
    skipped_text(n)                        -> câu báo "Bỏ qua n file…" dùng chung mọi nơi

Lọc/sắp xếp đường dẫn ở `models.collect_image_paths` (logic thuần, dùng chung).
"""
import os

from PyQt6.QtCore import QObject, QEvent, Qt, QTimer
from PyQt6.QtWidgets import QApplication

from models import collect_image_paths, save_pasted_image, is_image_path, remember_photo_dir


def _local_paths(mime) -> list[str]:
    if mime is None or not mime.hasUrls():
        return []
    out = []
    for u in mime.urls():
        if u.isLocalFile():
            p = u.toLocalFile()
            if p:
                out.append(os.path.normpath(p))
    return out


def mime_has_local_files(mime) -> bool:
    """Có file ảnh / thư mục cục bộ trong dữ liệu kéo (chỉ xét đuôi file + stat)."""
    return any(is_image_path(p) or os.path.isdir(p) for p in _local_paths(mime))


def _collect(local: list[str]) -> tuple[list[str], int]:
    images, rejected = collect_image_paths(local)
    if images:
        remember_photo_dir(images[0])
    return images, len(rejected)


def paths_from_mime(mime) -> tuple[list[str], int]:
    return _collect(_local_paths(mime))


def paths_from_clipboard() -> tuple[list[str], int]:
    """Ảnh trong clipboard: file đã Copy trong Explorer → đường dẫn; đường dẫn file dạng
    chữ → đường dẫn; ảnh (chụp màn hình, copy ảnh từ web) → lưu PNG rồi trả đường dẫn."""
    cb = QApplication.clipboard()
    mime = cb.mimeData()
    if mime is None:
        return [], 0
    local = _local_paths(mime)
    if local:
        return _collect(local)
    if mime.hasImage():
        path = save_pasted_image(cb.image())
        return ([path], 0) if path else ([], 1)
    if mime.hasText():
        lines = [t.strip().strip('"') for t in mime.text().splitlines() if t.strip()]
        if lines and all(os.path.exists(t) for t in lines):
            return _collect(lines)
    return [], 0


def skipped_text(n: int) -> str:
    """Câu báo file bị bỏ qua khi kéo thả / dán / chọn ảnh ("" nếu n = 0)."""
    if not n:
        return ""
    return (f"Bỏ qua {n} file không phải ảnh hỗ trợ hoặc không đọc được "
            "(JPG, PNG, BMP, WEBP, TIFF — ảnh HEIC cần đổi sang JPG).")


def running_as_admin() -> bool:
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


class _ImageDropFilter(QObject):
    """Bộ lọc sự kiện: nhận thả file ảnh trên widget được gắn (không cần kế thừa widget)."""

    def __init__(self, parent, callback):
        super().__init__(parent)
        self._cb = callback

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t in (QEvent.Type.DragEnter, QEvent.Type.DragMove):
            if mime_has_local_files(ev.mimeData()):
                # CopyAction (không acceptProposedAction): Shift+kéo đề xuất Move — trả Move
                # cho Explorer có thể khiến nó coi như đã DI CHUYỂN file gốc.
                ev.setDropAction(Qt.DropAction.CopyAction)
                ev.accept()
            else:
                ev.ignore()
            return True
        if t == QEvent.Type.Drop:
            local = _local_paths(ev.mimeData())
            if not local:
                ev.ignore()
                return True
            ev.setDropAction(Qt.DropAction.CopyAction)
            ev.accept()
            # xử lý SAU khi Explorer nhận kết quả thả (vòng lặp kéo thả OLE đang chờ),
            # để hộp thoại tiến trình / thông báo không chạy bên trong sự kiện thả
            QTimer.singleShot(0, lambda: self._cb(*_collect(local)))
            return True
        return False


def install_image_drop(widgets, callback):
    """Cho (các) widget nhận kéo thả file ảnh / thư mục. callback(paths, n_bỏ_qua) được gọi
    sau khi thả, với ảnh đã lọc + sắp xếp tên kiểu tự nhiên."""
    if not isinstance(widgets, (list, tuple)):
        widgets = [widgets]
    for w in widgets:
        w.setAcceptDrops(True)
        f = _ImageDropFilter(w, callback)
        w.installEventFilter(f)
