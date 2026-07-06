import os
import re

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox,
    QStackedWidget, QListWidget, QListWidgetItem, QProgressDialog,
    QAbstractItemView, QListView, QStyledItemDelegate, QScrollArea,
    QGridLayout, QToolButton, QFileDialog, QMessageBox, QApplication,
    QDialog, QDialogButtonBox,
)
from PyQt6.QtCore import Qt, QRectF, pyqtSignal, QSize, QRect
from PyQt6.QtGui import QPixmap, QPainter, QColor, QIcon, QPen

from constants import (
    ACCENT, GREEN, OUTPUT_DIR, BASE,
    STRIP_ASPECT, OV_COLS, OV_MASTER_W, PDF_1XN_PER_PAGE_CHOICES,
)
from models import (
    PtbItem, render_item, last_photo_dir, remember_photo_dir, resolve_regions,
)
from shapes import shape_from_any
from ui.helpers import btn_style, photo_thumb, combo_style, unique_path
from ui.frame_gallery import FrameGallery
from ui.strip_editor import StripEditor
from ui import pdf_export
from ui.batch_widgets import (
    PhotoDelegate, ORDER_ROLE, next_numbered_index,
    PhotoGrid as SharedPhotoGrid,
    OverviewTile as SharedOverviewTile,
    OverviewHolder as SharedOverviewHolder,
)

class PhotoGrid(QListWidget):
    """Thumbnail grid with ordered click-selection. Order drives PTB grouping."""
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
        # Thanh cuộn dọc LUÔN hiện + ngang LUÔN tắt: giữ bề rộng viewport ổn định,
        # tránh vòng lặp "scrollbar hiện/ẩn → relayout → đổi bề rộng" gây giật loạn xạ
        # khi thêm nhiều ảnh (đủ để tràn 1 trang).
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.setItemDelegate(PhotoDelegate())
        self.setStyleSheet(
            "QListWidget { background:#2a2a2a; border:1px solid #444; border-radius:4px; }"
            "QListWidget::item { margin:2px; }"
        )
        self.order: list[int] = []
        self._cell = -1                 # nhớ cell size để bỏ relayout dư thừa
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
        if cell == self._cell:           # không đổi → bỏ qua, tránh layout lặp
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

    def __init__(self, index: int):
        super().__init__()
        self.index = index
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
        icon_h = int(icon_w * STRIP_ASPECT)
        self.setIconSize(QSize(icon_w, icon_h))
        self.setFixedSize(tile_w, icon_h + self.TEXT_H + self.PAD)


class OverviewHolder(QWidget):
    """Container that resizes OV_COLS tiles to fill its width."""

    def __init__(self):
        super().__init__()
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
        avail = self.width() - m.left() - m.right() - sp * (OV_COLS - 1)
        tw = max(120, avail // OV_COLS)
        for t in self.tiles:
            t.apply_width(tw)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.resize_tiles()


class BatchMode(QWidget):
    """Batch mode: pick frames (cycling) + many photos → auto-create PTBs → export all."""

    def __init__(self):
        super().__init__()
        self.photos: list[str] = []
        self.items: list[PtbItem] = []
        self._editing_index = -1
        self._ov_tiles: list[SharedOverviewTile] = []

        self.stack = QStackedWidget()
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(self.stack)

        self.stack.addWidget(self._build_setup())     # 0 — setup
        self.stack.addWidget(self._build_overview())   # 1 — overview grid
        self.stack.addWidget(self._build_editor())     # 2 — single PTB editor

    # ── setup page ────────────────────────────────────────────────────────────
    def _build_setup(self) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)

        left = QWidget()
        left.setFixedWidth(820)
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        t1 = QLabel("1. Chọn khung (xoay vòng)")
        t1.setStyleSheet("color:#ccc; font-weight:bold;")
        lv.addWidget(t1)
        self.frame_gallery = FrameGallery(multi=True, cols=8)
        self.frame_gallery.selectionChanged.connect(self._update_setup_state)
        lv.addWidget(self.frame_gallery)
        h.addWidget(left)

        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(8)

        self.lbl_photos_title = QLabel("2. Nhập ảnh (bấm chọn ảnh theo thứ tự ghép)")
        self.lbl_photos_title.setStyleSheet("color:#ccc; font-weight:bold;")
        rv.addWidget(self.lbl_photos_title)

        bar = QHBoxLayout()
        b_add = QPushButton("➕ Thêm ảnh")
        b_add.clicked.connect(self._add_photos)
        b_add.setStyleSheet(btn_style(ACCENT))
        b_all = QPushButton("Chọn tất cả")
        b_all.clicked.connect(self._select_all_photos)
        b_all.setStyleSheet(btn_style("#555"))
        b_none = QPushButton("Bỏ chọn")
        b_none.clicked.connect(lambda: self.photo_list.clear_order())
        b_none.setStyleSheet(btn_style("#555"))
        b_rm = QPushButton("Xoá ảnh đã chọn")
        b_rm.clicked.connect(self._remove_selected)
        b_rm.setStyleSheet(btn_style("#555"))
        b_clear = QPushButton("Xoá hết")
        b_clear.clicked.connect(self._clear_photos)
        b_clear.setStyleSheet(btn_style("#555"))
        for b in (b_add, b_all, b_none):
            bar.addWidget(b)
        bar.addStretch()
        for b in (b_rm, b_clear):
            bar.addWidget(b)
        rv.addLayout(bar)

        self.photo_list = SharedPhotoGrid()
        self.photo_list.orderChanged.connect(self._update_setup_state)
        rv.addWidget(self.photo_list, stretch=1)

        self.setup_info = QLabel("")
        self.setup_info.setStyleSheet("color:#aaa;")
        rv.addWidget(self.setup_info)

        self.btn_generate = QPushButton("Tạo PTB →")
        self.btn_generate.setFixedHeight(40)
        self.btn_generate.setEnabled(False)
        self.btn_generate.clicked.connect(self._generate)
        self.btn_generate.setStyleSheet(btn_style(GREEN))
        rv.addWidget(self.btn_generate)

        h.addWidget(right, stretch=1)
        return w

    def _add_photos(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Chọn ảnh (thứ tự chọn = thứ tự ghép)",
            last_photo_dir(),
            "Ảnh (*.jpg *.jpeg *.png *.bmp *.webp *.tiff)"
        )
        if not paths:
            return
        remember_photo_dir(paths[0])
        prog = QProgressDialog("Đang nạp ảnh...", "Huỷ", 0, len(paths), self)
        prog.setWindowModality(Qt.WindowModality.WindowModal)
        prog.setMinimumDuration(0)
        added = 0
        for i, p in enumerate(paths):
            if prog.wasCanceled():
                break
            prog.setValue(i)
            prog.setLabelText(f"Đang nạp ảnh {i+1}/{len(paths)}...")
            QApplication.processEvents()
            self.photos.append(p)
            item = QListWidgetItem()
            item.setToolTip(f"{len(self.photos)}. {os.path.basename(p)}")
            icon = photo_thumb(p, 150)
            if icon:
                item.setIcon(icon)
            self.photo_list.addItem(item)
            added += 1
        prog.setValue(len(paths))
        self.photo_list.relayout()
        self._renumber()
        self._update_setup_state()
        QMessageBox.information(
            self, "Đã thêm ảnh",
            f"Đã thêm {added} ảnh.\nTổng cộng: {len(self.photos)} ảnh."
        )

    def _clear_photos(self):
        self.photos.clear()
        self.photo_list.clear()
        self.photo_list.order = []
        self._update_setup_state()

    def _select_all_photos(self):
        self.photo_list.select_all()

    def _remove_selected(self):
        rows = sorted(self.photo_list.ordered_rows(), reverse=True)
        if not rows:
            QMessageBox.information(self, "Chưa chọn", "Hãy bấm chọn ảnh cần xoá trước.")
            return
        for r in rows:
            del self.photos[r]
            self.photo_list.takeItem(r)
        self.photo_list.clear_order()
        self._renumber()
        self._update_setup_state()

    def _renumber(self):
        for i in range(self.photo_list.count()):
            self.photo_list.item(i).setToolTip(os.path.basename(self.photos[i]))

    def _selected_frame_slots(self) -> list[int]:
        """Slot counts (≥2) of selected frames, in selection order — the cyclic
        order batch generation uses. Frames with <2 regions are skipped."""
        counts = []
        for fp in self.frame_gallery.selected:
            c = len(resolve_regions(fp))
            if c >= 2:
                counts.append(c)
        return counts

    @staticmethod
    def _plan_ptbs(n_photos: int, slot_counts: list[int]):
        """Simulate cyclic frame assignment.
        Returns (n_ptbs, photos_in_last_ptb, capacity_of_last_ptb)."""
        if n_photos <= 0 or not slot_counts:
            return 0, 0, 0
        ptbs, used, gi, cap = 0, 0, 0, 0
        while used < n_photos:
            cap = slot_counts[gi % len(slot_counts)]
            ptbs += 1
            used += cap
            gi += 1
        return ptbs, cap - (used - n_photos), cap

    def _update_setup_state(self):
        n = len(self.photos)
        sel = len(self.photo_list.ordered_rows())
        f = len(self.frame_gallery.selected)
        self.lbl_photos_title.setText(f"2. Nhập ảnh — 📷 {n} ảnh · ✅ đã chọn {sel}")
        if sel > 0 and f > 0:
            slots = self._selected_frame_slots()
            ptbs, last_fill, last_cap = self._plan_ptbs(sel, slots)
            msg = f"Đã chọn {sel}/{n} ảnh · {f} khung → {ptbs} PTB"
            if last_cap and last_fill < last_cap:
                msg += f"  (PTB cuối chỉ có {last_fill}/{last_cap} ảnh)"
        else:
            msg = f"Đã chọn {sel}/{n} ảnh · {f} khung"
        self.setup_info.setText(msg)
        self.btn_generate.setEnabled(sel > 0 and f > 0)

    def _generate(self):
        chosen = [self.photos[r] for r in self.photo_list.ordered_rows()]
        if not chosen:
            QMessageBox.warning(self, "Chưa chọn ảnh",
                                "Hãy bấm chọn ảnh (theo thứ tự) trước khi tạo PTB.\n"
                                "Hoặc bấm 'Chọn tất cả'.")
            return
        frames = list(self.frame_gallery.selected)
        valid = []
        prog = QProgressDialog("Phân tích khung...", None, 0, len(frames), self)
        prog.setWindowModality(Qt.WindowModality.WindowModal)
        prog.setMinimumDuration(0)
        for i, fp in enumerate(frames):
            prog.setValue(i)
            QApplication.processEvents()
            wins = resolve_regions(fp)
            if len(wins) >= 2:
                valid.append((fp, wins))
        prog.setValue(len(frames))
        if not valid:
            QMessageBox.warning(self, "Lỗi", "Không có khung hợp lệ (cần ≥2 ô trong suốt).")
            return
        # Consume photos in order, each PTB taking exactly its frame's slot count
        # (frames cycle). Step MUST be the frame's real slot count, not a fixed
        # constant — otherwise 6-slot (2×3) frames reuse photos and 3-slot (1×3)
        # frames skip them.
        self.items = []
        start, gi = 0, 0
        while start < len(chosen):
            frame_path, wins = valid[gi % len(valid)]
            # Each PtbItem owns an independent copy of the shapes, so editing
            # regions on one PTB never bleeds into siblings sharing the frame.
            own = [shape_from_any(s.to_dict()) for s in wins]
            n = len(own)
            item = PtbItem(frame_path, own, n)
            for si, ph in enumerate(chosen[start:start + n]):
                item.slots[si].path = ph
            self.items.append(item)
            start += n
            gi += 1
        self._populate_overview()
        self.stack.setCurrentIndex(1)

    # ── overview page ─────────────────────────────────────────────────────────
    def _build_overview(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)

        bar = QHBoxLayout()
        back = QPushButton("← Sửa danh sách")
        back.clicked.connect(lambda: self.stack.setCurrentIndex(0))
        back.setStyleSheet(btn_style("#555"))
        bar.addWidget(back)
        self.overview_info = QLabel("")
        self.overview_info.setStyleSheet("color:#ccc; font-weight:bold;")
        bar.addWidget(self.overview_info)
        bar.addStretch()
        bar.addWidget(QLabel("Định dạng:"))
        self.batch_fmt = QComboBox()
        self.batch_fmt.addItems(["PNG", "JPG"])
        self.batch_fmt.setFixedWidth(80)
        self.batch_fmt.setStyleSheet(
            combo_style()
        )
        bar.addWidget(self.batch_fmt)
        b_export = QPushButton("💾 Xuất tất cả")
        b_export.setFixedHeight(38)
        b_export.clicked.connect(self._export_all)
        b_export.setStyleSheet(btn_style(GREEN))
        bar.addWidget(b_export)
        bar.addWidget(QLabel("1×4/trang:"))
        self.pdf_per_page = QComboBox()
        self.pdf_per_page.addItems([str(n) for n in PDF_1XN_PER_PAGE_CHOICES])
        self.pdf_per_page.setFixedWidth(56)
        self.pdf_per_page.setToolTip("Số strip 1×4 mỗi trang A4: 6 (co nhỏ) hoặc 5 (đúng 5×15cm)")
        self.pdf_per_page.setStyleSheet(combo_style())
        bar.addWidget(self.pdf_per_page)
        b_pdf = QPushButton("🖨 Xuất PDF A4")
        b_pdf.setFixedHeight(38)
        b_pdf.clicked.connect(self._export_pdf)
        b_pdf.setStyleSheet(btn_style(ACCENT))
        bar.addWidget(b_pdf)
        v.addLayout(bar)

        hint = QLabel("Khung vàng = PTB còn ô trống. Bấm vào một PTB để chỉnh sửa.")
        hint.setStyleSheet("color:#888; font-size:11px;")
        v.addWidget(hint)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border:none; background:#222; }")
        self.ov_holder = SharedOverviewHolder()
        scroll.setWidget(self.ov_holder)
        v.addWidget(scroll, stretch=1)
        return w

    def _populate_overview(self):
        for t in self._ov_tiles:
            t.setParent(None)
        self._ov_tiles.clear()
        prog = QProgressDialog("Tạo bản xem trước...", None, 0, len(self.items), self)
        prog.setWindowModality(Qt.WindowModality.WindowModal)
        prog.setMinimumDuration(0)
        for i, item in enumerate(self.items):
            prog.setValue(i)
            QApplication.processEvents()
            tile = SharedOverviewTile(i)
            tile.activated.connect(self._edit_item)
            tile.set_content(self._thumb_for(item), f"PTB {i+1}", item.is_partial())
            self._ov_tiles.append(tile)
            self.ov_holder.grid.addWidget(tile, i // OV_COLS, i % OV_COLS)
        prog.setValue(len(self.items))
        self.ov_holder.tiles = self._ov_tiles
        self.ov_holder.resize_tiles()
        self.overview_info.setText(f"{len(self.items)} PTB")

    def _thumb_for(self, item: PtbItem) -> QPixmap:
        w, h = OV_MASTER_W, int(OV_MASTER_W * STRIP_ASPECT)
        img = render_item(item, "PNG")
        if img is None:
            pm = QPixmap(w, h)
            pm.fill(Qt.GlobalColor.darkGray)
            return pm
        return QPixmap.fromImage(img).scaled(
            w, h,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )

    # ── editor page ───────────────────────────────────────────────────────────
    def _build_editor(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        bar = QHBoxLayout()
        back = QPushButton("← Về tổng quan")
        back.clicked.connect(self._back_to_overview)
        back.setStyleSheet(btn_style("#555"))
        bar.addWidget(back)
        self.editor_title = QLabel("")
        self.editor_title.setStyleSheet("color:#ccc; font-weight:bold;")
        bar.addWidget(self.editor_title)
        bar.addStretch()
        b_change_frame = QPushButton("Đổi khung")
        b_change_frame.clicked.connect(self._change_current_frame)
        b_change_frame.setStyleSheet(btn_style("#555"))
        bar.addWidget(b_change_frame)
        b_del = QPushButton("🗑 Xóa PTB")
        b_del.clicked.connect(self._delete_current_ptb)
        b_del.setStyleSheet(btn_style("#a33"))
        bar.addWidget(b_del)
        v.addLayout(bar)
        self.b_editor = StripEditor()
        v.addWidget(self.b_editor, stretch=1)
        return w

    def _change_current_frame(self):
        idx = self._editing_index
        if not (0 <= idx < len(self.items)):
            return
        frame_path = self._pick_replacement_frame()
        if not frame_path:
            return
        self._replace_item_frame(idx, frame_path)

    def _pick_replacement_frame(self) -> str | None:
        dlg = QDialog(self)
        dlg.setWindowTitle("Đổi khung PTB")
        dlg.resize(900, 620)

        v = QVBoxLayout(dlg)
        v.setContentsMargins(10, 10, 10, 10)
        v.setSpacing(8)

        hint = QLabel("Chọn khung mới cho PTB đang sửa.")
        hint.setStyleSheet("color:#ccc;")
        v.addWidget(hint)

        gallery = FrameGallery(multi=False, cols=8)
        v.addWidget(gallery, stretch=1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok |
            QDialogButtonBox.StandardButton.Cancel
        )
        ok_btn = buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok_btn.setText("Đổi khung")
        ok_btn.setEnabled(False)
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Hủy")
        gallery.selectionChanged.connect(
            lambda: ok_btn.setEnabled(bool(gallery.selected))
        )
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        v.addWidget(buttons)

        if dlg.exec() != QDialog.DialogCode.Accepted or not gallery.selected:
            return None
        return gallery.selected[0]

    def _replace_item_frame(self, idx: int, frame_path: str):
        old = self.items[idx]
        wins = resolve_regions(frame_path)
        if len(wins) < 2:
            QMessageBox.warning(
                self, "Khung không hợp lệ",
                "Khung mới cần có ít nhất 2 ô trong suốt."
            )
            return

        if len(wins) < len(old.slots) and any(s.path for s in old.slots[len(wins):]):
            if QMessageBox.question(
                self, "Khung ít ô hơn",
                "Khung mới có ít ô hơn PTB hiện tại.\n"
                "Các ảnh ở ô dư sẽ bị bỏ khỏi PTB này. Tiếp tục?"
            ) != QMessageBox.StandardButton.Yes:
                return

        new_windows = [shape_from_any(s.to_dict()) for s in wins]
        new_item = PtbItem(frame_path, new_windows, len(new_windows))
        for i in range(min(len(old.slots), len(new_item.slots))):
            old_slot = old.slots[i]
            new_slot = new_item.slots[i]
            new_slot.path = old_slot.path
            new_slot.zoom = old_slot.zoom
            new_slot.dx = old_slot.dx
            new_slot.dy = old_slot.dy
            new_slot.rotation = old_slot.rotation

        self.items[idx] = new_item
        self.b_editor.load_item(new_item)
        canvas = self.b_editor.canvas
        for i, slot in enumerate(new_item.slots):
            if slot.path:
                canvas.clamp_slot(i)
        canvas._render()
        self.editor_title.setText(f"Đang sửa PTB {idx + 1}")

    def _delete_current_ptb(self):
        idx = self._editing_index
        if not (0 <= idx < len(self.items)):
            return
        if QMessageBox.question(
            self, "Xóa PTB",
            f"Xóa PTB {idx + 1} khỏi danh sách?",
        ) != QMessageBox.StandardButton.Yes:
            return
        self.items.pop(idx)
        self.b_editor.clear()
        self._editing_index = -1
        self._populate_overview()
        self.stack.setCurrentIndex(1)

    def _edit_item(self, index: int):
        self._editing_index = index
        self.editor_title.setText(f"Đang sửa PTB {index + 1}")
        self.b_editor.load_item(self.items[index])
        self.stack.setCurrentIndex(2)

    def _back_to_overview(self):
        idx = self._editing_index
        if 0 <= idx < len(self._ov_tiles):
            item = self.items[idx]
            self._ov_tiles[idx].set_content(
                self._thumb_for(item), f"PTB {idx+1}", item.is_partial())
            self.ov_holder.resize_tiles()
        self.b_editor.clear()
        self.stack.setCurrentIndex(1)

    # ── batch export ──────────────────────────────────────────────────────────
    @staticmethod
    def _next_ptb_index(folder: str) -> int:
        """1 + highest N among existing 'PTB_<N>.<ext>' files, so a new export
        run continues numbering instead of overwriting a previous run."""
        return next_numbered_index(folder, "PTB")

    def _export_all(self):
        if not self.items:
            return
        folder = QFileDialog.getExistingDirectory(
            self, "Chọn thư mục lưu",
            OUTPUT_DIR if os.path.isdir(OUTPUT_DIR) else BASE
        )
        if not folder:
            return
        fmt = self.batch_fmt.currentText()
        ext = ".png" if fmt == "PNG" else ".jpg"
        # continue numbering after any PTB_NNN already in the folder so a second
        # export run never overwrites files from a previous one
        start = self._next_ptb_index(folder)
        prog = QProgressDialog("Đang xuất...", "Huỷ", 0, len(self.items), self)
        prog.setWindowModality(Qt.WindowModality.WindowModal)
        prog.setMinimumDuration(0)
        saved, failed = 0, []
        for i, item in enumerate(self.items):
            if prog.wasCanceled():
                break
            prog.setValue(i)
            prog.setLabelText(f"Đang xuất PTB {i+1}/{len(self.items)}...")
            QApplication.processEvents()
            img = render_item(item, fmt)
            name = f"PTB_{start + i:03d}{ext}"
            out = os.path.join(folder, name)
            if img is not None and img.save(out, fmt, -1 if fmt == "PNG" else 95):
                saved += 1
            else:
                failed.append(name)
        prog.setValue(len(self.items))
        msg = f"Đã xuất {saved}/{len(self.items)} PTB vào:\n{folder}"
        if failed:
            msg += f"\n\nLỗi: {', '.join(failed)}"
        QMessageBox.information(self, "Hoàn tất", msg)

    def _export_pdf(self):
        """Xuất batch ra 1 file PDF A4 chất lượng cao để in màu (chức năng bổ sung)."""
        if not self.items:
            return
        default = unique_path(os.path.join(
            OUTPUT_DIR if os.path.isdir(OUTPUT_DIR) else BASE, "photobooth_A4.pdf"))
        path, _ = QFileDialog.getSaveFileName(
            self, "Lưu PDF A4", default, "PDF (*.pdf)")
        if not path:
            return
        per_page = int(self.pdf_per_page.currentText())
        prog = QProgressDialog("Đang tạo PDF...", "Huỷ", 0, len(self.items), self)
        prog.setWindowModality(Qt.WindowModality.WindowModal)
        prog.setMinimumDuration(0)
        try:
            n_pages, n_strips = pdf_export.export_pdf(
                self.items, path, per_page_1xn=per_page, progress=prog)
        except Exception as e:
            prog.close()
            QMessageBox.critical(self, "Lỗi", f"Không tạo được PDF:\n{e}")
            return
        prog.setValue(len(self.items))
        QMessageBox.information(
            self, "Hoàn tất",
            f"Đã tạo PDF: {n_strips} strip trên {n_pages} trang A4.\n{path}\n\n"
            "⚠ Khi in: chọn tỉ lệ 100% / \"Actual size\" (KHÔNG \"Fit to page\") "
            "để kích thước cắt chính xác.")
