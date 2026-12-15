"""
update_dialog.py — UI kiểm tra & cài cập nhật (logic ở `updater.py`).

- `CheckThread`: hỏi GitHub ở luồng nền → `found(dict | None)` / `failed(str)`.
- `InstallThread`: tải zip (có tiến độ, hủy được) rồi `updater.install` → `done(exe_path)`.
- `UpdateDialog`: hiện phiên bản hiện tại/mới, ghi chú phát hành, nút "Cập nhật ngay";
  cài xong thì chạy lại exe mới và thoát app.
"""
import os

from PyQt6.QtWidgets import (
    QApplication, QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QProgressBar, QTextBrowser, QMessageBox,
)
from PyQt6.QtCore import QThread, pyqtSignal, Qt

import updater
from constants import APP_VERSION, GREEN
from ui.helpers import btn_style


class CheckThread(QThread):
    found = pyqtSignal(object)      # dict thông tin bản mới, hoặc None nếu đã mới nhất
    failed = pyqtSignal(str)

    def run(self):
        try:
            self.found.emit(updater.check_latest())
        except updater.UpdateError as e:
            self.failed.emit(str(e))


class InstallThread(QThread):
    progress = pyqtSignal(int, int)  # đã tải, tổng (byte)
    stage = pyqtSignal(str)
    done = pyqtSignal(str)           # exe để chạy lại
    failed = pyqtSignal(str)

    def __init__(self, info: dict, parent=None):
        super().__init__(parent)
        self._info = info
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        try:
            zip_path = os.path.join(updater.download_dir(), f"update_{self._info['version']}.zip")
            updater.download(self._info["url"], zip_path,
                             on_progress=lambda d, t: self.progress.emit(d, t),
                             should_cancel=lambda: self._cancel)
            self.stage.emit("Đang cài đặt…")
            self.done.emit(updater.install(zip_path))
        except updater.UpdateError as e:
            self.failed.emit(str(e))
        except Exception as e:      # lỗi bất ngờ (quyền ghi, ổ đầy…) không được làm sập app
            self.failed.emit(f"Cập nhật thất bại: {e}")


def _mb(n: int) -> str:
    return f"{n / 1024 / 1024:.0f} MB"


class UpdateDialog(QDialog):
    """Mở với `info` (đã kiểm tra sẵn) hoặc None (tự kiểm tra khi mở)."""

    def __init__(self, parent=None, info: dict | None = None):
        super().__init__(parent)
        self.setWindowTitle("Kiểm tra cập nhật")
        self.setMinimumWidth(460)
        self._info = info
        self._check: CheckThread | None = None
        self._install: InstallThread | None = None

        v = QVBoxLayout(self)
        v.setSpacing(10)
        v.addWidget(QLabel(f"Phiên bản đang dùng: <b>{APP_VERSION}</b>"))
        self.lbl = QLabel()
        self.lbl.setWordWrap(True)
        self.lbl.setStyleSheet("font-size:14px;")
        v.addWidget(self.lbl)
        self.notes = QTextBrowser()
        self.notes.setMaximumHeight(180)
        self.notes.setVisible(False)
        v.addWidget(self.notes)
        self.bar = QProgressBar()
        self.bar.setVisible(False)
        v.addWidget(self.bar)

        row = QHBoxLayout()
        row.addStretch()
        self.btn_update = QPushButton("Cập nhật ngay")
        self.btn_update.setStyleSheet(btn_style(GREEN))
        self.btn_update.setVisible(False)
        self.btn_update.clicked.connect(self._start_install)
        self.btn_close = QPushButton("Đóng")
        self.btn_close.setStyleSheet(btn_style("#555555"))
        self.btn_close.clicked.connect(self.reject)
        row.addWidget(self.btn_update)
        row.addWidget(self.btn_close)
        v.addLayout(row)

        if info is None:
            self._run_check()
        else:
            self._show_found(info)

    # ── kiểm tra ─────────────────────────────────────────────────────────────
    def _run_check(self):
        self.lbl.setText("Đang kiểm tra bản mới…")
        self._check = CheckThread(self)
        self._check.found.connect(self._on_checked)
        self._check.failed.connect(lambda msg: self.lbl.setText(f"⚠ {msg}"))
        self._check.start()

    def _on_checked(self, info):
        if info is None:
            self.lbl.setText("✔ Bạn đang dùng phiên bản mới nhất.")
        else:
            self._show_found(info)

    def _show_found(self, info: dict):
        self._info = info
        size = f" ({_mb(info['size'])})" if info.get("size") else ""
        self.lbl.setText(
            f"🎉 Có phiên bản mới: <b>{info['version']}</b>{size}<br>"
            "Bấm <b>Cập nhật ngay</b>: phần mềm tự tải, cài và mở lại. "
            "Hãy xuất/lưu ảnh đang làm trước. Khung và vùng khung bạn đã chỉnh được giữ nguyên.")
        if info.get("notes"):
            self.notes.setMarkdown(info["notes"])
            self.notes.setVisible(True)
        self.btn_update.setVisible(True)
        if not updater.is_frozen():
            self.btn_update.setEnabled(False)
            self.btn_update.setToolTip("Đang chạy từ mã nguồn — dùng git pull để cập nhật.")

    # ── tải + cài ────────────────────────────────────────────────────────────
    def _start_install(self):
        self.btn_update.setEnabled(False)
        self.btn_close.setText("Hủy")
        self.bar.setVisible(True)
        self.bar.setRange(0, 0)
        self.lbl.setText("Đang tải bản cập nhật…")
        self._install = InstallThread(self._info, self)
        self._install.progress.connect(self._on_progress)
        self._install.stage.connect(self._on_stage)
        self._install.done.connect(self._on_installed)
        self._install.failed.connect(self._on_failed)
        self._install.start()

    def _on_progress(self, done: int, total: int):
        if total:
            self.bar.setRange(0, 100)
            self.bar.setValue(int(done * 100 / total))
            self.lbl.setText(f"Đang tải… {_mb(done)} / {_mb(total)}")
        else:
            self.lbl.setText(f"Đang tải… {_mb(done)}")

    def _on_stage(self, text: str):
        self.btn_close.setEnabled(False)       # đang ghi file — không cho hủy giữa chừng
        self.bar.setRange(0, 0)
        self.lbl.setText(text)

    def _on_failed(self, msg: str):
        self.bar.setVisible(False)
        self.btn_close.setEnabled(True)
        self.btn_close.setText("Đóng")
        self.btn_update.setEnabled(True)
        self.lbl.setText(f"⚠ {msg}")

    def _on_installed(self, exe_path: str):
        QMessageBox.information(
            self, "Cập nhật xong",
            f"Đã cài phiên bản {self._info['version']}. Phần mềm sẽ khởi động lại.")
        try:
            updater.restart(exe_path)
        except Exception as e:
            QMessageBox.warning(self, "Cập nhật", f"Hãy tự mở lại phần mềm. ({e})")
        QApplication.quit()

    def reject(self):
        if self._install is not None and self._install.isRunning():
            self._install.cancel()
            self._install.wait(5000)
        if self._check is not None and self._check.isRunning():
            self._check.wait(11000)
        super().reject()
