import os

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox,
    QStackedWidget, QListWidgetItem, QProgressDialog, QScrollArea,
    QFileDialog, QMessageBox, QApplication,
)
from PyQt6.QtCore import Qt, QRectF, QMarginsF
from PyQt6.QtGui import QPixmap, QPainter, QPdfWriter, QPageSize, QPageLayout

from constants import (
    ACCENT, GREEN, OUTPUT_DIR, BASE, A4_W_MM, A4_H_MM, A4_PHOTO_DPI,
    A4_PHOTO_SLOTS, OV_MASTER_W,
)
from models import (
    PtbItem, render_item, render_item_scaled, last_photo_dir, remember_photo_dir,
    new_a4_photo_item,
)
from ui.helpers import btn_style, photo_thumb, combo_style, unique_path
from ui.strip_editor import StripEditor
from ui.batch_widgets import PhotoGrid, OverviewTile, OverviewHolder, next_numbered_index

A4_ASPECT = A4_H_MM / A4_W_MM


class A4PhotoMode(QWidget):
    """A4 3x3 photo-sheet mode with fixed print geometry."""

    def __init__(self):
        super().__init__()
        self.photos: list[str] = []
        self.items: list[PtbItem] = []
        self._editing_index = -1
        self._ov_tiles: list[OverviewTile] = []

        self.stack = QStackedWidget()
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(self.stack)

        self.stack.addWidget(self._build_setup())
        self.stack.addWidget(self._build_overview())
        self.stack.addWidget(self._build_editor())

    # ── setup page ──────────────────────────────────────────────────────
    def _build_setup(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)

        title = QLabel("Nhập ảnh (bấm chọn ảnh theo thứ tự ghép)")
        title.setStyleSheet("color:#ccc; font-weight:bold;")
        v.addWidget(title)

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
        v.addLayout(bar)

        self.photo_list = PhotoGrid()
        self.photo_list.orderChanged.connect(self._update_setup_state)
        v.addWidget(self.photo_list, stretch=1)

        self.setup_info = QLabel("")
        self.setup_info.setStyleSheet("color:#aaa;")
        v.addWidget(self.setup_info)

        self.btn_generate = QPushButton("Tạo tờ A4 →")
        self.btn_generate.setFixedHeight(40)
        self.btn_generate.setEnabled(False)
        self.btn_generate.clicked.connect(self._generate)
        self.btn_generate.setStyleSheet(btn_style(GREEN))
        v.addWidget(self.btn_generate)
        self._update_setup_state()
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

    def _update_setup_state(self):
        n = len(self.photos)
        sel = len(self.photo_list.ordered_rows())
        sheets = (sel + A4_PHOTO_SLOTS - 1) // A4_PHOTO_SLOTS if sel else 0
        msg = f"Đã chọn {sel}/{n} ảnh · {sheets} tờ A4"
        if sel and sel % A4_PHOTO_SLOTS:
            msg += f"  (tờ cuối có {sel % A4_PHOTO_SLOTS}/{A4_PHOTO_SLOTS} ảnh)"
        self.setup_info.setText(msg)
        self.btn_generate.setEnabled(sel > 0)

    def _generate(self):
        chosen = [self.photos[r] for r in self.photo_list.ordered_rows()]
        if not chosen:
            QMessageBox.warning(
                self, "Chưa chọn ảnh",
                "Hãy bấm chọn ảnh (theo thứ tự) trước khi tạo tờ A4.\n"
                "Hoặc bấm 'Chọn tất cả'."
            )
            return
        self.items = []
        for start in range(0, len(chosen), A4_PHOTO_SLOTS):
            item = new_a4_photo_item()
            for si, ph in enumerate(chosen[start:start + A4_PHOTO_SLOTS]):
                item.slots[si].set_photo(ph)
            self.items.append(item)
        self._populate_overview()
        self.stack.setCurrentIndex(1)

    # ── overview page ───────────────────────────────────────────────────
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
        self.batch_fmt.setStyleSheet(combo_style())
        bar.addWidget(self.batch_fmt)
        b_export = QPushButton("💾 Xuất tất cả")
        b_export.setFixedHeight(38)
        b_export.clicked.connect(self._export_all)
        b_export.setStyleSheet(btn_style(GREEN))
        bar.addWidget(b_export)
        b_pdf = QPushButton("🖨 Xuất PDF A4")
        b_pdf.setFixedHeight(38)
        b_pdf.clicked.connect(self._export_pdf)
        b_pdf.setStyleSheet(btn_style(ACCENT))
        bar.addWidget(b_pdf)
        v.addLayout(bar)

        hint = QLabel("Khung vàng = tờ A4 còn ô trống. Bấm vào một tờ để chỉnh ảnh.")
        hint.setStyleSheet("color:#888; font-size:11px;")
        v.addWidget(hint)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border:none; background:#222; }")
        self.ov_holder = OverviewHolder()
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
            tile = OverviewTile(i, aspect=A4_ASPECT)
            tile.activated.connect(self._edit_item)
            tile.set_content(self._thumb_for(item), f"A4 {i+1}", item.is_partial())
            self._ov_tiles.append(tile)
            self.ov_holder.grid.addWidget(tile, i // self.ov_holder.cols, i % self.ov_holder.cols)
        prog.setValue(len(self.items))
        self.ov_holder.tiles = self._ov_tiles
        self.ov_holder.resize_tiles()
        self.overview_info.setText(f"{len(self.items)} tờ A4")

    def _thumb_for(self, item: PtbItem) -> QPixmap:
        w, h = OV_MASTER_W, int(OV_MASTER_W * A4_ASPECT)
        img = render_item_scaled(item, (w, h), "PNG")
        if img is None:
            pm = QPixmap(w, h)
            pm.fill(Qt.GlobalColor.darkGray)
            return pm
        return QPixmap.fromImage(img)

    # ── editor page ─────────────────────────────────────────────────────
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
        b_del = QPushButton("🗑 Xóa tờ A4")
        b_del.clicked.connect(self._delete_current_sheet)
        b_del.setStyleSheet(btn_style("#a33"))
        bar.addWidget(b_del)
        v.addLayout(bar)
        self.editor = StripEditor(allow_region_edit=False, default_bg="#808080",
                                  focus_on_click=True)
        v.addWidget(self.editor, stretch=1)
        return w

    def _delete_current_sheet(self):
        idx = self._editing_index
        if not (0 <= idx < len(self.items)):
            return
        if QMessageBox.question(
            self, "Xóa tờ A4",
            f"Xóa tờ A4 {idx + 1} khỏi danh sách?",
        ) != QMessageBox.StandardButton.Yes:
            return
        self.items.pop(idx)
        self.editor.clear()
        self._editing_index = -1
        self._populate_overview()
        self.stack.setCurrentIndex(1)

    def _edit_item(self, index: int):
        self._editing_index = index
        self.editor_title.setText(f"Đang sửa tờ A4 {index + 1}")
        self.editor.load_item(self.items[index])
        self.stack.setCurrentIndex(2)

    def _back_to_overview(self):
        idx = self._editing_index
        if 0 <= idx < len(self._ov_tiles):
            item = self.items[idx]
            self._ov_tiles[idx].set_content(
                self._thumb_for(item), f"A4 {idx+1}", item.is_partial())
            self.ov_holder.resize_tiles()
        self.editor.clear()
        self.stack.setCurrentIndex(1)

    # ── export ──────────────────────────────────────────────────────────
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
        start = next_numbered_index(folder, "A4")
        prog = QProgressDialog("Đang xuất...", "Huỷ", 0, len(self.items), self)
        prog.setWindowModality(Qt.WindowModality.WindowModal)
        prog.setMinimumDuration(0)
        saved, failed = 0, []
        for i, item in enumerate(self.items):
            if prog.wasCanceled():
                break
            prog.setValue(i)
            prog.setLabelText(f"Đang xuất A4 {i+1}/{len(self.items)}...")
            QApplication.processEvents()
            img = render_item(item, fmt)
            name = f"A4_{start + i:03d}{ext}"
            out = os.path.join(folder, name)
            if img is not None and img.save(out, fmt, -1 if fmt == "PNG" else 95):
                saved += 1
            else:
                failed.append(name)
        prog.setValue(len(self.items))
        msg = f"Đã xuất {saved}/{len(self.items)} tờ A4 vào:\n{folder}"
        if failed:
            msg += f"\n\nLỗi: {', '.join(failed)}"
        QMessageBox.information(self, "Hoàn tất", msg)

    def _export_pdf(self):
        if not self.items:
            return
        default = unique_path(os.path.join(
            OUTPUT_DIR if os.path.isdir(OUTPUT_DIR) else BASE, "a4_3x3.pdf"))
        path, _ = QFileDialog.getSaveFileName(
            self, "Lưu PDF A4", default, "PDF (*.pdf)")
        if not path:
            return
        prog = QProgressDialog("Đang tạo PDF...", "Huỷ", 0, len(self.items), self)
        prog.setWindowModality(Qt.WindowModality.WindowModal)
        prog.setMinimumDuration(0)
        try:
            n_pages = self._write_pdf(path, prog)
        except Exception as e:
            prog.close()
            QMessageBox.critical(self, "Lỗi", f"Không tạo được PDF:\n{e}")
            return
        prog.setValue(len(self.items))
        QMessageBox.information(
            self, "Hoàn tất",
            f"Đã tạo PDF: {n_pages} trang A4.\n{path}\n\n"
            "⚠ Khi in: chọn tỉ lệ 100% / \"Actual size\" (KHÔNG \"Fit to page\") "
            "để kích thước cắt chính xác.")

    def _write_pdf(self, path: str, progress: QProgressDialog) -> int:
        writer = QPdfWriter(path)
        writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
        writer.setPageOrientation(QPageLayout.Orientation.Portrait)
        writer.setResolution(A4_PHOTO_DPI)
        writer.setPageMargins(QMarginsF(0, 0, 0, 0))

        painter = QPainter(writer)
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
        )
        try:
            for i, item in enumerate(self.items):
                if i > 0:
                    writer.newPage()
                if progress.wasCanceled():
                    return i
                progress.setValue(i)
                QApplication.processEvents()
                img = render_item(item, "JPG")
                if img is not None:
                    painter.drawImage(QRectF(0, 0, img.width(), img.height()), img)
        finally:
            painter.end()
        return len(self.items)
