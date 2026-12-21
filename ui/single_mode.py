import os

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QComboBox, QFileDialog, QMessageBox,
)
from PyQt6.QtCore import pyqtSignal

from constants import ACCENT, GREEN, SLOTS_PER_PTB, OUTPUT_DIR, IMAGE_FILE_FILTER
from models import (
    PtbItem, render_item, last_photo_dir, remember_photo_dir, resolve_regions,
    delete_frame, frame_display_name, assign_paths, is_readable_image,
)
from ui.helpers import btn_style, unique_path, combo_style
from ui.frame_gallery import FrameGallery
from ui.strip_editor import StripEditor
from ui.file_drop import skipped_text


class SingleMode(QWidget):
    """Single-strip mode: pick one frame, load photos, edit, export."""
    framesChanged = pyqtSignal()   # emitted when a frame is deleted

    def __init__(self):
        super().__init__()
        self.item: PtbItem | None = None
        self._last_export_dir = OUTPUT_DIR   # remember folder for the next export

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        # left: frame gallery
        left = QWidget()
        left.setFixedWidth(400)
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        title = QLabel("Chọn khung")
        title.setStyleSheet("color:#ccc; font-weight:bold;")
        lv.addWidget(title)
        self.gallery = FrameGallery(multi=False)
        self.gallery.selectionChanged.connect(self._on_frame)
        lv.addWidget(self.gallery)
        root.addWidget(left)

        # right: editor + toolbar
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(8)

        top = QHBoxLayout()
        self.btn_load = QPushButton(f"Tải {SLOTS_PER_PTB} ảnh")
        self.btn_load.setFixedHeight(38)
        self.btn_load.setEnabled(False)
        self.btn_load.clicked.connect(self._load_photos)
        self.btn_load.setStyleSheet(btn_style(ACCENT))
        top.addWidget(self.btn_load)
        top.addStretch()

        top.addWidget(QLabel("Định dạng:"))
        self.fmt = QComboBox()
        self.fmt.addItems(["PNG", "JPG"])
        self.fmt.setFixedWidth(80)
        self.fmt.setStyleSheet(combo_style())
        top.addWidget(self.fmt)
        self.btn_export = QPushButton("💾 Xuất ảnh")
        self.btn_export.setFixedHeight(38)
        self.btn_export.setEnabled(False)
        self.btn_export.clicked.connect(self._export)
        self.btn_export.setStyleSheet(btn_style(GREEN))
        top.addWidget(self.btn_export)

        self.btn_delete = QPushButton("🗑 Xóa khung")
        self.btn_delete.setFixedHeight(38)
        self.btn_delete.setEnabled(False)
        self.btn_delete.clicked.connect(self._delete_frame)
        self.btn_delete.setStyleSheet(btn_style("#a33"))
        top.addWidget(self.btn_delete)
        rv.addLayout(top)

        self.editor = StripEditor()
        self.editor.photosChanged.connect(self._update_export_enabled)
        rv.addWidget(self.editor, stretch=1)
        root.addWidget(right, stretch=1)

    def _on_frame(self):
        if not self.gallery.selected:
            return
        path = self.gallery.selected[0]
        windows = resolve_regions(path)
        if len(windows) < 2:
            QMessageBox.warning(
                self, "Khung không hợp lệ",
                "Khung này không có đủ ô trong suốt (cần ≥2 ô).\n"
                "Hãy chọn khung photobooth dạng strip."
            )
            return
        old = self.item
        self.item = PtbItem(path, windows, len(windows))
        if old and len(old.slots) == len(self.item.slots):
            for ns, os_ in zip(self.item.slots, old.slots):
                ns.copy_from(os_)
        self.editor.load_item(self.item)
        self.btn_load.setText(f"Tải {len(windows)} ảnh")
        self.btn_load.setEnabled(True)
        self.btn_delete.setEnabled(True)
        self._update_export_enabled()

    def _delete_frame(self):
        if self.item is None:
            return
        path = self.item.frame_path
        name = frame_display_name(path)
        if QMessageBox.question(
            self, "Xóa khung",
            f"Xóa khung '{name}'?\nFile sẽ bị xóa khỏi thư mục frames/.",
        ) != QMessageBox.StandardButton.Yes:
            return
        try:
            delete_frame(path)
        except OSError as e:
            QMessageBox.critical(self, "Lỗi", f"Không xóa được file:\n{e}")
            return
        self.item = None
        self.editor.clear()
        self.btn_load.setEnabled(False)
        self.btn_delete.setEnabled(False)
        self._update_export_enabled()
        self.framesChanged.emit()

    def _load_photos(self):
        if self.item is None:
            return
        n = len(self.item.slots)
        paths, _ = QFileDialog.getOpenFileNames(
            self, f"Chọn ảnh (tối đa {n})",
            last_photo_dir(), IMAGE_FILE_FILTER)
        if not paths:
            return
        remember_photo_dir(paths[0])
        ok = [p for p in paths if is_readable_image(p)]
        if not ok:
            self.editor.show_notice(skipped_text(len(paths)))
            return
        assign_paths(self.item, ok[:n], 0, only_empty=False, keep_color=False)
        self.editor.load_item(self.item)
        self._update_export_enabled()
        if len(ok) < len(paths):
            self.editor.show_notice(skipped_text(len(paths) - len(ok)))
        paths = ok
        if len(paths) > n:
            QMessageBox.information(
                self, "Đã chọn nhiều ảnh",
                f"Bạn chọn {len(paths)} ảnh nhưng khung chỉ có {n} ô.\n"
                f"Đã dùng {n} ảnh đầu tiên."
            )

    def _update_export_enabled(self):
        self.btn_export.setEnabled(self.item is not None and self.item.filled() > 0)

    def _export(self):
        if self.item is None or self.item.filled() == 0:
            return
        fmt = self.fmt.currentText()
        ext = ".png" if fmt == "PNG" else ".jpg"
        folder = self._last_export_dir if os.path.isdir(self._last_export_dir) else OUTPUT_DIR
        os.makedirs(folder, exist_ok=True)
        # default to a fresh, non-colliding name so repeated exports don't overwrite
        default = unique_path(os.path.join(folder, "photobooth" + ext))
        save_path, _ = QFileDialog.getSaveFileName(
            self, "Lưu ảnh", default,
            "PNG Image (*.png)" if fmt == "PNG" else "JPEG Image (*.jpg)"
        )
        if not save_path:
            return
        self._last_export_dir = os.path.dirname(save_path)
        img = render_item(self.item, fmt)
        if img is None:
            QMessageBox.critical(self, "Lỗi", "Không thể tạo ảnh.")
            return
        ok = img.save(save_path, fmt, -1 if fmt == "PNG" else 95)
        if ok:
            QMessageBox.information(self, "Thành công", f"Đã lưu:\n{save_path}")
        else:
            QMessageBox.critical(self, "Lỗi", "Không thể lưu file.")
