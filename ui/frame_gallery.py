import os

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QScrollArea, QGridLayout,
    QLabel, QToolButton, QLineEdit,
)
from PyQt6.QtCore import Qt, pyqtSignal, QSize
from PyQt6.QtGui import QPixmap, QPainter, QColor, QIcon

from constants import FRAMES_DIR, ACCENT
from ui.helpers import line_edit_style
import models as m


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
        if self._checked_visual:
            border_w, border = 4, "#ff1f1f"   # selected: thick red, clearly visible
        else:
            border_w, border = 2, "#444"
        self.setStyleSheet(
            f"QToolButton {{ border:{border_w}px solid {border}; background:#000000;"
            f"border-radius:6px; padding:0px; }}"
            "QToolButton:hover { border-color:#ff8080; }"
        )


class FrameGallery(QWidget):
    """Scrollable grid of frame thumbnails. Supports single or multi selection."""
    selectionChanged = pyqtSignal()

    _CHIP_ON = (
        "QToolButton { background:%s; color:white; border:none;"
        "border-radius:10px; font-size:11px; padding:2px 8px; }" % ACCENT
    )
    _CHIP_OFF = (
        "QToolButton { background:#2a2a2a; color:#aaa; border:1px solid #444;"
        "border-radius:10px; font-size:11px; padding:2px 8px; }"
        "QToolButton:hover { background:#3a3a3a; color:#ddd; }"
    )

    def __init__(self, multi: bool = False):
        super().__init__()
        self.multi = multi
        self.selected: list[str] = []
        self._thumbs: dict[str, FrameThumb] = {}
        self._active_layout: str | None = None   # None = show all

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Tìm khung...")
        self.search.setStyleSheet(line_edit_style())
        self.search.textChanged.connect(self._apply_filter)
        v.addWidget(self.search)

        # layout filter chips
        chips_row = QHBoxLayout()
        chips_row.setSpacing(4)
        chips_row.setContentsMargins(0, 0, 0, 0)
        self._chip_btns: dict[str | None, QToolButton] = {}
        for tag in [None] + m.LAYOUTS:
            label = "Tất cả" if tag is None else tag
            btn = QToolButton()
            btn.setText(label)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _, t=tag: self._set_layout_filter(t))
            self._chip_btns[tag] = btn
            chips_row.addWidget(btn)
        chips_row.addStretch()
        v.addLayout(chips_row)
        self._update_chips()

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
        self._apply_filter()
        self.selectionChanged.emit()

    def refresh_layout_tags(self):
        """Re-apply filter after layout tags may have changed (called by FrameManager)."""
        self._apply_filter()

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

    def _set_layout_filter(self, tag: str | None):
        self._active_layout = tag
        self._update_chips()
        self._apply_filter()

    def _update_chips(self):
        for tag, btn in self._chip_btns.items():
            btn.setStyleSheet(
                self._CHIP_ON if tag == self._active_layout else self._CHIP_OFF
            )

    def _apply_filter(self):
        text = self.search.text().lower()
        visible_count = 0
        for p, t in self._thumbs.items():
            name_ok = text in os.path.basename(p).lower()
            if self._active_layout is None:
                layout_ok = True
            else:
                layout_ok = m.get_layout(p) == self._active_layout
            visible = name_ok and layout_ok
            t.setVisible(visible)
            if visible:
                visible_count += 1

    def clear_selection(self):
        self.selected = []
        for t in self._thumbs.values():
            t.set_selected(False)
