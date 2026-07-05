import os
import re

from PyQt6.QtWidgets import (
    QListWidget, QStyledItemDelegate, QAbstractItemView, QListView, QToolButton,
    QWidget, QGridLayout,
)
from PyQt6.QtCore import Qt, QRectF, pyqtSignal, QSize, QRect
from PyQt6.QtGui import QPainter, QColor, QIcon, QPen, QPixmap

from constants import ACCENT, OV_COLS, STRIP_ASPECT

ORDER_ROLE = Qt.ItemDataRole.UserRole + 1


class PhotoDelegate(QStyledItemDelegate):
    """Draws selection border + order-number badge on chosen thumbnails."""

    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        order = index.data(ORDER_ROLE)
        if not order:
            return
        r = option.rect
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(ACCENT), 3))
        painter.drawRoundedRect(QRectF(r.adjusted(3, 3, -3, -3)), 5, 5)
        d = max(20, min(34, r.width() // 4))
        bx, by = r.left() + 7, r.top() + 7
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(ACCENT))
        painter.drawEllipse(bx, by, d, d)
        f = painter.font()
        f.setBold(True)
        f.setPixelSize(int(d * 0.55))
        painter.setFont(f)
        painter.setPen(QColor("white"))
        painter.drawText(QRect(bx, by, d, d), Qt.AlignmentFlag.AlignCenter, str(order))
        painter.restore()


class PhotoGrid(QListWidget):
    """Thumbnail grid with ordered click-selection. Order drives item grouping."""
    COLS = 8
    orderChanged = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setFlow(QListView.Flow.LeftToRight)
        self.setWrapping(True)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setUniformItemSizes(True)
        self.setSpacing(0)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.setItemDelegate(PhotoDelegate())
        self.setStyleSheet(
            "QListWidget { background:#2a2a2a; border:1px solid #444; border-radius:4px; }"
            "QListWidget::item { margin:2px; }"
        )
        self.order: list[int] = []
        self._cell = -1
        self.itemClicked.connect(self._on_click)

    def _on_click(self, item):
        row = self.row(item)
        if row in self.order:
            self.order.remove(row)
        else:
            self.order.append(row)
        self._refresh_badges()

    def select_all(self):
        self.order = list(range(self.count()))
        self._refresh_badges()

    def clear_order(self):
        self.order = []
        self._refresh_badges()

    def _refresh_badges(self):
        pos = {row: i + 1 for i, row in enumerate(self.order)}
        for row in range(self.count()):
            self.item(row).setData(ORDER_ROLE, pos.get(row))
        self.viewport().update()
        self.orderChanged.emit()

    def ordered_rows(self) -> list[int]:
        return list(self.order)

    def relayout(self):
        vw = self.viewport().width()
        cell = max(48, vw // self.COLS)
        if cell == self._cell:
            return
        self._cell = cell
        self.setGridSize(QSize(cell, cell))
        self.setIconSize(QSize(cell - 10, cell - 10))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.relayout()


class OverviewTile(QToolButton):
    activated = pyqtSignal(int)
    PAD = 14
    TEXT_H = 26

    def __init__(self, index: int, aspect: float = STRIP_ASPECT):
        super().__init__()
        self.index = index
        self.aspect = aspect
        self._pm: QPixmap | None = None
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        self.clicked.connect(lambda: self.activated.emit(self.index))

    def set_content(self, pixmap: QPixmap, label: str, warn: bool):
        self._pm = pixmap
        self.setIcon(QIcon(pixmap))
        self.setText(label)
        border = "#d48a00" if warn else "#555"
        self.setStyleSheet(
            f"QToolButton {{ border:2px solid {border}; background:#3a3a3a;"
            f"border-radius:6px; color:#ddd; font-size:11px; padding-top:4px; }}"
            "QToolButton:hover { border-color:#88ccff; }"
        )

    def apply_width(self, tile_w: int):
        icon_w = max(60, tile_w - self.PAD)
        icon_h = int(icon_w * self.aspect)
        self.setIconSize(QSize(icon_w, icon_h))
        self.setFixedSize(tile_w, icon_h + self.TEXT_H + self.PAD)


class OverviewHolder(QWidget):
    """Container that resizes overview tiles to fill its width."""

    def __init__(self, cols: int = OV_COLS):
        super().__init__()
        self.cols = cols
        self.setStyleSheet("background:#222;")
        self.grid = QGridLayout(self)
        self.grid.setSpacing(10)
        self.grid.setContentsMargins(10, 10, 10, 10)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.tiles: list[OverviewTile] = []

    def resize_tiles(self):
        if not self.tiles:
            return
        m = self.grid.contentsMargins()
        sp = self.grid.spacing()
        avail = self.width() - m.left() - m.right() - sp * (self.cols - 1)
        tw = max(120, avail // self.cols)
        for t in self.tiles:
            t.apply_width(tw)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.resize_tiles()


def next_numbered_index(folder: str, prefix: str) -> int:
    """Return 1 + highest N among existing '<prefix>_<N>.<ext>' files."""
    pat = re.compile(rf"^{re.escape(prefix)}_(\d+)\.\w+$", re.IGNORECASE)
    mx = 0
    try:
        for f in os.listdir(folder):
            mobj = pat.match(f)
            if mobj:
                mx = max(mx, int(mobj.group(1)))
    except OSError:
        pass
    return mx + 1
