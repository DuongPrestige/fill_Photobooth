import sys
import os

from PyQt6.QtWidgets import QApplication

from constants import OUTPUT_DIR, FRAMES_DIR
from ui.main_window import MainWindow
import updater

if __name__ == "__main__":
    updater.cleanup_old_files()     # xóa exe .old / file tạm của lần cập nhật trước
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    os.makedirs(FRAMES_DIR, exist_ok=True)
    app = QApplication(sys.argv)
    app.setApplicationName("Photobooth Strip Composer")
    win = MainWindow()
    win.showMaximized()             # mở toàn màn hình (vẫn còn thanh tiêu đề / taskbar)
    sys.exit(app.exec())
