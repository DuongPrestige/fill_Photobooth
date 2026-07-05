from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QStackedWidget,
)
from PyQt6.QtCore import Qt

from ui.single_mode import SingleMode
from ui.batch_mode import BatchMode
from ui.a4_photo_mode import A4PhotoMode
from ui.frame_manager import FrameManager


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Photobooth Strip Composer")
        self.setMinimumSize(1100, 720)
        self.resize(1320, 820)
        self._apply_theme()

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(8)

        switch = QHBoxLayout()
        self._mode_btns = [
            QPushButton("📷  Ghép từng PTB"),
            QPushButton("🗂  Ghép nhiều PTB"),
            QPushButton("🖼  Quản lý khung"),
            QPushButton("Ghép ảnh bo góc"),
        ]
        for i, b in enumerate(self._mode_btns):
            b.setFixedHeight(40)
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _, idx=i: self._set_mode(idx))
            switch.addWidget(b)
        switch.addStretch()
        root.addLayout(switch)

        self.pages = QStackedWidget()
        self.single_mode = SingleMode()
        self.batch_mode = BatchMode()
        self.a4_photo_mode = A4PhotoMode()
        self.frame_manager = FrameManager()
        self.pages.addWidget(self.single_mode)
        self.pages.addWidget(self.batch_mode)
        self.pages.addWidget(self.frame_manager)
        self.pages.addWidget(self.a4_photo_mode)
        root.addWidget(self.pages, stretch=1)

        # any mode that adds/removes frames refreshes every gallery
        self.frame_manager.framesChanged.connect(self._reload_all_galleries)
        self.single_mode.framesChanged.connect(self._reload_all_galleries)
        # layout tag change only needs a lightweight filter refresh (no disk reload)
        self.frame_manager.layoutChanged.connect(self._refresh_layout_filters)

        self._set_mode(0)

    def _reload_all_galleries(self):
        self.single_mode.gallery.reload()
        self.batch_mode.frame_gallery.reload()
        self.frame_manager.gallery.reload()

    def _refresh_layout_filters(self):
        self.single_mode.gallery.refresh_layout_tags()
        self.batch_mode.frame_gallery.refresh_layout_tags()

    def _set_mode(self, idx: int):
        self.pages.setCurrentIndex(idx)
        on = ("QPushButton { background:#0078d4; color:white; border:none;"
              "border-radius:6px; font-size:14px; font-weight:bold; }")
        off = ("QPushButton { background:#3a3a3a; color:#bbb; border:none;"
               "border-radius:6px; font-size:14px; }"
               "QPushButton:hover { background:#454545; }")
        for i, b in enumerate(self._mode_btns):
            b.setChecked(i == idx)
            b.setStyleSheet(on if i == idx else off)

    def _apply_theme(self):
        self.setStyleSheet("""
            QMainWindow, QWidget { background:#1e1e1e; color:#ddd;
                font-family:'Segoe UI', Arial; }
            QLabel { color:#ddd; }
            QScrollBar:vertical { background:#2a2a2a; width:9px; border-radius:4px; }
            QScrollBar::handle:vertical { background:#555; border-radius:4px; min-height:20px; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0; }
        """)
