import os
import re

from PyQt6.QtWidgets import (
    QListWidget, QListWidgetItem, QStyledItemDelegate, QStyleOptionViewItem, QStyle,
    QAbstractItemView, QListView, QToolButton, QWidget, QGridLayout, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
    QFileDialog, QMessageBox, QProgressDialog, QApplication,
)
from PyQt6.QtCore import Qt, QRectF, pyqtSignal, QSize, QRect, QMimeData, QUrl, QTimer
from PyQt6.QtGui import QPainter, QColor, QIcon, QPen, QPixmap, QShortcut, QKeySequence

from constants import ACCENT, OV_COLS, STRIP_ASPECT, IMAGE_FILE_FILTER
from models import last_photo_dir, remember_photo_dir, render_item
from ui.helpers import btn_style, photo_thumb
from ui.file_drop import install_image_drop, paths_from_clipboard, running_as_admin

ORDER_ROLE = Qt.ItemDataRole.UserRole + 1
PATH_ROLE = Qt.ItemDataRole.UserRole + 2
# cạnh dài thumbnail ảnh nhập (px). Icon KHÔNG phóng to quá ảnh nguồn → phải ≥ ô lớn nhất của
# PhotoGrid / PhotoTray (dải 4 hàng trên màn 1440p ≈ 280px), không thì ảnh nhỏ giữa ô to
THUMB_PX = 300


def fit_icon_grid(view: QListView, cols: int, min_cell: int = 48, pad: int = 10):
    """Chia đều bề ngang viewport của lưới icon thành `cols` ô vuông (icon = ô − pad).
    Dùng chung: PhotoGrid (số cột cố định) và PhotoTray (số cột theo bề rộng dải).
    `width - 1`: QListView xuống dòng khi mép ô CHẠM mép phải (cols × ô == bề rộng → mất 1 cột)."""
    cell = max(min_cell, (view.viewport().width() - 1) // max(1, cols))
    if view.gridSize() != QSize(cell, cell):
        view.setGridSize(QSize(cell, cell))
        view.setIconSize(QSize(cell - pad, cell - pad))


class PhotoDelegate(QStyledItemDelegate):
    """Thumbnail trong ô VUÔNG (cạnh = iconSize của lưới): ảnh vừa khít, giữ tỉ lệ, căn giữa —
    ảnh dọc / ngang lẫn lộn không bị cắt hay tràn ô (ô đều nhau theo setUniformItemSizes).
    Ảnh có số (thứ tự chọn / số lần dùng) → viền + huy hiệu bám theo đúng khung ảnh."""

    def sizeHint(self, option, index):
        s = option.decorationSize            # = iconSize của view
        return QSize(s.width() + 4, s.height() + 4)

    def paint(self, painter, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        icon = QIcon(opt.icon)               # BẢN SAO — opt.icon là tham chiếu vào struct C++
        opt.icon = QIcon()                   # nền / chọn / hover do style vẽ, ảnh tự vẽ bên dưới
        opt.features &= ~QStyleOptionViewItem.ViewItemFeature.HasDecoration
        style = opt.widget.style() if opt.widget is not None else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)
        box = option.rect.adjusted(2, 2, -2, -2)
        r = QStyle.alignedRect(option.direction, Qt.AlignmentFlag.AlignCenter,
                               icon.actualSize(box.size()), box)
        icon.paint(painter, r)
        order = index.data(ORDER_ROLE)
        if not order:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(ACCENT), 3))
        painter.drawRoundedRect(QRectF(r).adjusted(1.5, 1.5, -1.5, -1.5), 5, 5)
        d = max(20, min(34, option.rect.width() // 4))   # cùng cỡ cho ảnh dọc lẫn ngang
        bx, by = r.left() + 5, r.top() + 5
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
        fit_icon_grid(self, self.COLS)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.relayout()


class PhotoPool(QWidget):
    """Kho ảnh nhập (dùng chung A4 + Ghép nhiều PTB): nút Thêm/Dán/Chọn/Xoá + lưới
    thumbnail chọn theo thứ tự (PhotoGrid) + kéo thả file/thư mục + Ctrl+V.

    `photos` là list song song với hàng của `grid` — chỉ sửa qua các hàm của lớp này.
    """
    changed = pyqtSignal()          # thêm / xoá ảnh hoặc đổi thứ tự chọn

    def __init__(self, parent=None):
        super().__init__(parent)
        self.photos: list[str] = []
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)

        bar = QHBoxLayout()
        b_add = QPushButton("➕ Thêm ảnh")
        b_add.clicked.connect(self.pick_files)
        b_add.setStyleSheet(btn_style(ACCENT))
        b_paste = QPushButton("📋 Dán ảnh")
        b_paste.setToolTip("Dán ảnh / file ảnh đã copy (Ctrl+V)")
        b_paste.clicked.connect(self.paste)
        b_paste.setStyleSheet(btn_style("#555"))
        b_all = QPushButton("Chọn tất cả")
        b_all.clicked.connect(self.select_all)
        b_all.setStyleSheet(btn_style("#555"))
        b_none = QPushButton("Bỏ chọn")
        b_none.clicked.connect(lambda: self.grid.clear_order())
        b_none.setStyleSheet(btn_style("#555"))
        b_rm = QPushButton("Xoá ảnh đã chọn")
        b_rm.clicked.connect(self.remove_selected)
        b_rm.setStyleSheet(btn_style("#555"))
        b_clear = QPushButton("Xoá hết")
        b_clear.clicked.connect(self.clear)
        b_clear.setStyleSheet(btn_style("#555"))
        for b in (b_add, b_paste, b_all, b_none):
            bar.addWidget(b)
        bar.addStretch()
        for b in (b_rm, b_clear):
            bar.addWidget(b)
        v.addLayout(bar)

        self.grid = PhotoGrid()
        self.grid.orderChanged.connect(self.changed)
        v.addWidget(self.grid, stretch=1)

        hint = "Kéo thả ảnh / thư mục vào đây · Ctrl+V để dán ảnh"
        if running_as_admin():
            hint += ("  ⚠ App đang chạy quyền Administrator: Windows chặn kéo thả từ "
                     "Explorer — hãy mở app bình thường")
        self.status = QLabel(hint)
        self.status.setStyleSheet("color:#888; font-size:11px;")
        self.status.setWordWrap(True)
        v.addWidget(self.status)

        install_image_drop([self, self.grid.viewport()], self.add_paths)
        sc = QShortcut(QKeySequence.StandardKey.Paste, self)
        sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        sc.activated.connect(self.paste)

    # ── thêm ảnh ────────────────────────────────────────────────────────────
    def pick_files(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Chọn ảnh (thứ tự chọn = thứ tự ghép)", last_photo_dir(), IMAGE_FILE_FILTER)
        if paths:
            remember_photo_dir(paths[0])
            self.add_paths(paths)

    def paste(self):
        paths, rejected = paths_from_clipboard()
        if not paths and not rejected:
            self.status.setText("Clipboard không có ảnh hoặc file ảnh để dán.")
            return
        self.add_paths(paths, rejected)

    def add_paths(self, paths: list[str], rejected: int = 0, quiet: bool = False) -> int:
        """Thêm ảnh vào cuối danh sách (cho phép trùng — in 1 ảnh nhiều lần).
        File không đọc được bị bỏ qua và báo trong dòng trạng thái; `quiet` = không bật hộp
        thoại cảnh báo (dùng khi tự thêm ảnh người dùng vừa đặt vào ô)."""
        paths = list(paths)
        if not paths and not rejected:
            self.status.setText("Không tìm thấy ảnh hỗ trợ trong mục vừa thả / dán.")
            return 0
        prog = None
        if len(paths) > 12:
            prog = QProgressDialog("Đang nạp ảnh...", "Huỷ", 0, len(paths), self)
            prog.setWindowModality(Qt.WindowModality.WindowModal)
            prog.setMinimumDuration(0)
        added = 0
        for i, p in enumerate(paths):
            if prog is not None:
                if prog.wasCanceled():
                    break
                prog.setValue(i)
                prog.setLabelText(f"Đang nạp ảnh {i + 1}/{len(paths)}...")
                QApplication.processEvents()
            icon = photo_thumb(p, THUMB_PX)
            if icon is None:
                rejected += 1
                continue
            self.photos.append(p)
            item = QListWidgetItem()
            item.setToolTip(os.path.basename(p))
            item.setIcon(icon)
            item.setData(PATH_ROLE, p)
            self.grid.addItem(item)
            added += 1
        if prog is not None:
            prog.setValue(len(paths))
        self.grid.relayout()
        msg = f"Đã thêm {added} ảnh · tổng {len(self.photos)} ảnh"
        if rejected:
            msg += f" · bỏ qua {rejected} file không phải ảnh hỗ trợ / không đọc được"
        self.status.setText(msg)
        self.changed.emit()
        if added == 0 and rejected and not quiet:
            QMessageBox.warning(
                self, "Không thêm được ảnh",
                f"{rejected} file không phải ảnh hỗ trợ hoặc không đọc được.\n"
                "Hỗ trợ: JPG, PNG, BMP, WEBP, TIFF (ảnh HEIC của iPhone cần đổi sang JPG).")
        return added

    # ── xoá / chọn ──────────────────────────────────────────────────────────
    def select_all(self):
        self.grid.select_all()

    def remove_selected(self):
        rows = sorted(self.grid.ordered_rows(), reverse=True)
        if not rows:
            QMessageBox.information(self, "Chưa chọn", "Hãy bấm chọn ảnh cần xoá trước.")
            return
        for r in rows:
            del self.photos[r]
            self.grid.takeItem(r)
        self.grid.clear_order()       # phát changed qua orderChanged

    def clear(self):
        self.photos.clear()
        self.grid.clear()
        self.grid.order = []
        self.grid._refresh_badges()   # phát changed qua orderChanged

    # ── đọc ─────────────────────────────────────────────────────────────────
    def ordered_paths(self) -> list[str]:
        return [self.photos[r] for r in self.grid.ordered_rows()]

    def icon(self, row: int) -> QIcon:
        return self.grid.item(row).icon()


class PhotoTray(QListWidget):
    """Dải ảnh đã nhập, đặt dọc cạnh tờ đang sửa. Kéo ảnh vào ô trên tờ; double-click
    = đặt vào ô đang chọn. Huy hiệu số = số lần ảnh đang được dùng trên các tờ.
    LUÔN COLS (4) ảnh / hàng, ô vuông = bề rộng / COLS — kéo mép dải chỉ phóng to / thu nhỏ ảnh.
    `fit_width()` = bề rộng mặc định (ô ≈ chiều cao / FIT_ROWS → dải rộng ≈ nửa chiều cao): mode đặt
    dải trong QSplitter, tự giữ bề rộng này (`fitWidthChanged` khi chiều cao đổi) tới khi người dùng
    kéo tay cầm."""
    photoActivated = pyqtSignal(str)
    fitWidthChanged = pyqtSignal(int)
    COLS = 4
    FIT_ROWS = 8
    MIN_WIDTH = 220         # 4 cột × ô ~50px
    DEFAULT_WIDTH = 290     # sizeHint lúc chưa biết chiều cao thật

    def __init__(self):
        super().__init__()
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setFlow(QListView.Flow.LeftToRight)
        self.setWrapping(True)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setUniformItemSizes(True)
        self.setSpacing(0)
        self.setMinimumWidth(self.MIN_WIDTH)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
        self.setDefaultDropAction(Qt.DropAction.CopyAction)
        # CHỈ cho sao chép: thả nhầm ra Explorer / Thùng rác mà cho Move thì Windows sẽ
        # di chuyển / xóa ẢNH GỐC của khách
        self.setSupportedDragActions(Qt.DropAction.CopyAction)
        self.setItemDelegate(PhotoDelegate())
        self.setStyleSheet(
            "QListWidget { background:#2a2a2a; border:1px solid #444; border-radius:4px; }"
            "QListWidget::item:selected { background:#0078d455; }")
        self.setToolTip("Kéo ảnh vào ô trên tờ · double-click: đặt vào ô đang chọn")
        self.itemDoubleClicked.connect(
            lambda it: self.photoActivated.emit(it.data(PATH_ROLE)))

    def sizeHint(self):
        return QSize(self.DEFAULT_WIDTH, 400)

    def fit_width(self) -> int:
        """Bề rộng mặc định của widget: COLS ô cỡ chiều-cao/FIT_ROWS (gồm viền + thanh cuộn)."""
        cell = max(48, self.viewport().height() // self.FIT_ROWS)
        return self.COLS * cell + 1 + (self.width() - self.viewport().width())

    def relayout(self):
        fit_icon_grid(self, self.COLS)

    def resizeEvent(self, event):          # (QAbstractScrollArea: nhận resize của viewport)
        super().resizeEvent(event)
        self.relayout()
        if event.size().height() != event.oldSize().height():
            # báo SAU sự kiện này: đổi bề rộng ngay trong resizeEvent (lồng nhau) làm Qt bỏ lần
            # resize kế tiếp của viewport → lưới giữ cỡ ô cũ; và kéo tay cầm splitter phát
            # splitterMoved SAU khi đổi cỡ → phải để cờ "người dùng tự kéo" kịp bật
            QTimer.singleShot(0, self._emit_fit_width)

    def _emit_fit_width(self):
        self.fitWidthChanged.emit(self.fit_width())

    def set_photos(self, paths: list[str], icons: list[QIcon]):
        self.clear()
        for p, ic in zip(paths, icons):
            it = QListWidgetItem()
            it.setIcon(ic)
            it.setData(PATH_ROLE, p)
            it.setToolTip(os.path.basename(p))
            self.addItem(it)

    def set_usage(self, counts: dict[str, int]):
        for r in range(self.count()):
            it = self.item(r)
            n = counts.get(it.data(PATH_ROLE), 0)
            it.setData(ORDER_ROLE, n or None)
            name = os.path.basename(it.data(PATH_ROLE))
            it.setToolTip(f"{name}\nĐang dùng {n} lần" if n else f"{name}\nChưa dùng")
        self.viewport().update()

    # kéo ra ngoài: dữ liệu dạng URL file → canvas xử lý chung với ảnh kéo từ Explorer
    def mimeTypes(self):
        return ["text/uri-list"]

    def mimeData(self, items):
        md = QMimeData()
        md.setUrls([QUrl.fromLocalFile(it.data(PATH_ROLE)) for it in items])
        return md


class OverviewTile(QToolButton):
    activated = pyqtSignal(int)
    filesDropped = pyqtSignal(int, list, int)   # (index, ảnh, số file bỏ qua) — enable_file_drop()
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

    def enable_file_drop(self):
        """Cho thả file ảnh lên ô xem trước → phát filesDropped(index, paths)."""
        install_image_drop(self, lambda paths, rej: self.filesDropped.emit(self.index, paths, rej))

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

    def add_tile(self, tile: "OverviewTile"):
        """Thêm ô xem trước vào cuối lưới (không dựng lại các ô cũ)."""
        i = len(self.tiles)
        self.tiles.append(tile)
        self.grid.addWidget(tile, i // self.cols, i % self.cols)

    def clear_tiles(self):
        for t in self.tiles:
            t.setParent(None)
        self.tiles.clear()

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


def export_numbered(parent, items: list, folder: str, prefix: str, fmt: str,
                    label: str) -> tuple[int, list[str]]:
    """Xuất từng item ra `<prefix>_<N>.png/.jpg` trong `folder`, N nối tiếp số đã có (không ghi
    đè lần xuất trước), có hộp tiến trình + Hủy. Trả (số file đã lưu, tên file lỗi).
    Dùng chung BatchMode (PTB) + A4PhotoMode (A4)."""
    ext = ".png" if fmt == "PNG" else ".jpg"
    start = next_numbered_index(folder, prefix)
    prog = QProgressDialog("Đang xuất...", "Huỷ", 0, len(items), parent)
    prog.setWindowModality(Qt.WindowModality.WindowModal)
    prog.setMinimumDuration(0)
    saved, failed = 0, []
    for i, item in enumerate(items):
        if prog.wasCanceled():
            break
        prog.setValue(i)
        prog.setLabelText(f"Đang xuất {label} {i + 1}/{len(items)}...")
        QApplication.processEvents()
        img = render_item(item, fmt)
        name = f"{prefix}_{start + i:03d}{ext}"
        if img is not None and img.save(os.path.join(folder, name), fmt,
                                        -1 if fmt == "PNG" else 95):
            saved += 1
        else:
            failed.append(name)
    prog.setValue(len(items))
    return saved, failed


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
