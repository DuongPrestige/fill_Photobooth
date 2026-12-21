import os

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox,
    QStackedWidget, QProgressDialog, QScrollArea, QFileDialog, QMessageBox, QApplication,
    QDialog, QDialogButtonBox,
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPixmap

from constants import (
    ACCENT, GREEN, OUTPUT_DIR, BASE, STRIP_ASPECT, OV_MASTER_W, PDF_1XN_PER_PAGE_CHOICES,
)
from models import PtbItem, render_item, resolve_regions
from shapes import shape_from_any
from ui.helpers import btn_style, combo_style, unique_path
from ui.frame_gallery import FrameGallery
from ui.strip_editor import StripEditor
from ui import pdf_export
from ui.batch_widgets import (
    PhotoPool, OverviewTile, OverviewHolder, next_numbered_index, export_numbered,
)


class BatchMode(QWidget):
    """Batch mode: pick frames (cycling) + many photos → auto-create PTBs → export all."""

    def __init__(self):
        super().__init__()
        self.items: list[PtbItem] = []
        self._editing_index = -1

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

        self.pool = PhotoPool()
        self.pool.changed.connect(self._update_setup_state)
        self.photos = self.pool.photos          # cùng 1 list (PhotoPool quản lý)
        self.photo_list = self.pool.grid
        rv.addWidget(self.pool, stretch=1)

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
                item.slots[si].set_photo(ph)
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
        self.ov_holder = OverviewHolder()
        scroll.setWidget(self.ov_holder)
        v.addWidget(scroll, stretch=1)
        return w

    def _populate_overview(self):
        self.ov_holder.clear_tiles()
        prog = QProgressDialog("Tạo bản xem trước...", None, 0, len(self.items), self)
        prog.setWindowModality(Qt.WindowModality.WindowModal)
        prog.setMinimumDuration(0)
        for i, item in enumerate(self.items):
            prog.setValue(i)
            QApplication.processEvents()
            tile = OverviewTile(i)
            tile.activated.connect(self._edit_item)
            tile.set_content(self._thumb_for(item), f"PTB {i+1}", item.is_partial())
            self.ov_holder.add_tile(tile)
        prog.setValue(len(self.items))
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
            new_item.slots[i].copy_from(old.slots[i])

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
        if 0 <= idx < len(self.ov_holder.tiles):
            item = self.items[idx]
            self.ov_holder.tiles[idx].set_content(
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
        # nối tiếp số PTB_NNN đã có trong thư mục → lần xuất sau không ghi đè lần trước
        saved, failed = export_numbered(self, self.items, folder, "PTB",
                                        self.batch_fmt.currentText(), "PTB")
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
