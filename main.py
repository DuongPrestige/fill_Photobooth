import sys
import os

from PyQt6.QtWidgets import QApplication

from constants import OUTPUT_DIR, FRAMES_DIR
from ui.main_window import MainWindow

if __name__ == "__main__":
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    os.makedirs(FRAMES_DIR, exist_ok=True)
    app = QApplication(sys.argv)
    app.setApplicationName("Photobooth Strip Composer")
    win = MainWindow()
    win.show()
    sys.exit(app.exec())
