import os

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QScrollArea, QGridLayout, QLabel, QToolButton, QLineEdit,
)
from PyQt6.QtCore import Qt, pyqtSignal, QSize
from PyQt6.QtGui import QPixmap, QPainter, QColor, QIcon

from constants import FRAMES_DIR, ACCENT
from ui.helpers import line_edit_style


class FrameThumb(QToolButton):
    activated = pyqtSignal(str)

    THUMB_W = 82
    THUMB_H = 247

    def __init__(self, path: str):
        super().__init__()
        self.path = path
        self._checked_visual = False
        self.setFixedSize(self.THUMB_W + 10, self.THUMB_H + 10)
        self.setToolTip(os.path.basename(path))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._build_icon()
        self._apply_style()
        self.clicked.connect(lambda: self.activated.emit(self.path))

    def _build_icon(self):
        pix = QPixmap(self.path)
        bg = QPixmap(self.THUMB_W, self.THUMB_H)
        bg.fill(QColor("#000000"))
        if not pix.isNull():
            p = QPainter(bg)
            scaled = pix.scaled(
                self.THUMB_W, self.THUMB_H,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            x = (self.THUMB_W - scaled.width()) // 2
            y = (self.THUMB_H - scaled.height()) // 2
            p.drawPixmap(x, y, scaled)
            p.end()
        self.setIcon(QIcon(bg))
        self.setIconSize(QSize(self.THUMB_W, self.THUMB_H))

    def set_selected(self, on: bool):
        self._checked_visual = on
        self._apply_style()

    def _apply_style(self):
        border = ACCENT if self._checked_visual else "#444"
        self.setStyleSheet(
            f"QToolButton {{ border:2px solid {border}; background:#000000;"
            f"border-radius:6px; padding:0px; }}"
            "QToolButton:hover { border-color:#88ccff; }"
        )


class FrameGallery(QWidget):
    """Scrollable grid of frame thumbnails. Supports single or multi selection."""
    selectionChanged = pyqtSignal()

    def __init__(self, multi: bool = False):
        super().__init__()
        self.multi = multi
        self.selected: list[str] = []
        self._thumbs: dict[str, FrameThumb] = {}

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Tìm khung...")
        self.search.setStyleSheet(line_edit_style())
        self.search.textChanged.connect(self._filter)
        v.addWidget(self.search)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { border:none; background:#000000; }")
        holder = QWidget()
        holder.setStyleSheet("background:#000000;")
        self.grid = QGridLayout(holder)
        self.grid.setSpacing(6)
        self.grid.setContentsMargins(4, 4, 4, 4)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll.setWidget(holder)
        v.addWidget(scroll)

        self._load()

    def _load(self):
        if not os.path.isdir(FRAMES_DIR):
            self.grid.addWidget(QLabel("Thư mục frames/ không tồn tại"), 0, 0)
            return
        paths = sorted(
            os.path.join(FRAMES_DIR, f)
            for f in os.listdir(FRAMES_DIR)
            if f.lower().endswith(".png")
        )
        if not paths:
            lbl = QLabel("Chưa có khung trong frames/")
            lbl.setStyleSheet("color:#888;")
            self.grid.addWidget(lbl, 0, 0)
            return
        COLS = 4
        for i, p in enumerate(paths):
            t = FrameThumb(p)
            t.activated.connect(self._on_thumb)
            self._thumbs[p] = t
            self.grid.addWidget(t, i // COLS, i % COLS)

    def reload(self):
        """Rebuild the thumbnail grid from disk (after add/delete of frames)."""
        while self.grid.count():
            it = self.grid.takeAt(0)
            w = it.widget()
            if w is not None:
                w.setParent(None)
        self._thumbs.clear()
        self.selected = []
        self._load()
        self._filter(self.search.text())
        self.selectionChanged.emit()

    def _on_thumb(self, path: str):
        if self.multi:
            if path in self.selected:
                self.selected.remove(path)
            else:
                self.selected.append(path)
            self._thumbs[path].set_selected(path in self.selected)
        else:
            for p, t in self._thumbs.items():
                t.set_selected(p == path)
            self.selected = [path]
        self.selectionChanged.emit()

    def _filter(self, text: str):
        text = text.lower()
        for p, t in self._thumbs.items():
            t.setVisible(text in os.path.basename(p).lower())

    def clear_selection(self):
        self.selected = []
        for t in self._thumbs.values():
            t.set_selected(False)
