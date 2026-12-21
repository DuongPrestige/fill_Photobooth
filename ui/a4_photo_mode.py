"""
a4_photo_mode.py — Chế độ "Ghép ảnh bo góc": ghép ảnh lên tờ A4 (bố cục tùy chỉnh) để in.

Ba trang (QStackedWidget):
    0 Nhập ảnh   : PhotoPool (thêm / kéo thả / dán) + chọn bố cục tờ + "Tạo tờ A4" / "Tờ trắng"
    1 Tổng quan  : lưới các tờ; thả ảnh lên 1 tờ = điền ô trống, thả ra vùng trống = tờ mới;
                   ⚙ đổi kích thước ảnh (A4LayoutDialog) + hoàn tác; xuất PNG/JPG + PDF
    2 Sửa 1 tờ   : PhotoTray (kéo ảnh vào ô) + StripEditor (thả / dán / đổi chỗ / chỉnh ảnh)

Hình học ở `sheet_layout`; đặt ảnh / đổi bố cục ở `models` (assign_paths, apply_sheet_spec).
Mỗi tờ giữ bố cục riêng (`PtbItem.sheet_spec`) → đổi/xóa preset không đổi tờ đã tạo.
"""
import os
from collections import Counter, OrderedDict

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox, QStackedWidget,
    QProgressDialog, QScrollArea, QFileDialog, QMessageBox, QApplication, QDialog, QSplitter,
    QSizePolicy,
)
from PyQt6.QtCore import Qt, QRectF
from PyQt6.QtGui import QPixmap, QPainter

import sheet_layout as sl
from constants import (
    ACCENT, GREEN, OUTPUT_DIR, BASE, A4_W_MM, A4_H_MM, A4_PHOTO_DPI, OV_MASTER_W,
    IMAGE_FILE_FILTER,
)
from models import (
    PtbItem, render_item, render_item_scaled, last_photo_dir, remember_photo_dir,
    new_a4_photo_item, item_spec, assign_paths, apply_sheet_spec, snapshot_items,
    restore_snapshot, make_sheets, overflow_slots,
)
from ui.helpers import btn_style, combo_style, unique_path, ask_choice
from ui.strip_editor import StripEditor
from ui.strip_canvas import paint_slot_outlines
from ui.batch_widgets import (
    PhotoPool, PhotoTray, OverviewTile, OverviewHolder, export_numbered,
)
from ui.a4_layout_dialog import A4LayoutDialog, SheetSpecCombo
from ui.file_drop import install_image_drop, skipped_text
from ui.pdf_export import open_a4_pdf

A4_ASPECT = A4_H_MM / A4_W_MM
PAGE_SETUP, PAGE_OVERVIEW, PAGE_EDITOR = 0, 1, 2


def _norm(path: str) -> str:
    return os.path.normcase(os.path.normpath(path))


class A4PhotoMode(QWidget):
    """Ghép ảnh lên tờ A4 theo bố cục tùy chỉnh (mặc định 3×3 chuẩn)."""

    def __init__(self):
        super().__init__()
        self.items: list[PtbItem] = []
        self._spec: sl.SheetSpec = sl.last_used_spec()
        self._editing_index = -1
        self._undo = None                 # snapshot trước lần đổi bố cục gần nhất
        self._undo_buttons: list[QPushButton] = []
        self._spec_combos: list[SheetSpecCombo] = []
        self._warned_load = False

        self.stack = QStackedWidget()
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(self.stack)
        self.stack.addWidget(self._build_setup())
        self.stack.addWidget(self._build_overview())
        self.stack.addWidget(self._build_editor())
        self._set_spec(self._spec, remember=False)
        self._set_undo(None)

    def showEvent(self, event):
        super().showEvent(event)
        if not self._warned_load:
            self._warned_load = True
            err = sl.take_load_error()
            if err:
                QMessageBox.warning(
                    self, "File preset bị lỗi",
                    "Không đọc được file preset kích thước A4 — tạm dùng danh sách preset "
                    f"trống.\n\n{err}")

    def _spec_combo(self) -> SheetSpecCombo:
        combo = SheetSpecCombo()
        combo.setToolTip("Bố cục cho tờ A4 tạo mới (số ảnh, kích thước ảnh, khe, lề)")
        combo.specChosen.connect(self._set_spec)
        self._spec_combos.append(combo)
        return combo

    # ── trang 0: nhập ảnh ───────────────────────────────────────────────────
    def _build_setup(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)

        title = QLabel("Nhập ảnh (bấm chọn ảnh theo thứ tự ghép) — kéo thả ảnh / thư mục "
                       "vào đây hoặc Ctrl+V để dán")
        title.setStyleSheet("color:#ccc; font-weight:bold;")
        v.addWidget(title)

        self.pool = PhotoPool()
        self.pool.changed.connect(self._on_pool_changed)
        v.addWidget(self.pool, stretch=1)

        lay = QHBoxLayout()
        lbl = QLabel("Bố cục tờ A4:")
        lbl.setStyleSheet("color:#ccc;")
        lay.addWidget(lbl)
        lay.addWidget(self._spec_combo())
        b_cfg = QPushButton("⚙ Kích thước ảnh…")
        b_cfg.setToolTip("Đổi số ảnh, kích thước ảnh, khe, lề trên tờ A4 — lưu thành preset")
        b_cfg.setStyleSheet(btn_style("#555"))
        b_cfg.clicked.connect(lambda: self._open_layout_dialog(-1, for_new=True))
        lay.addWidget(b_cfg)
        lay.addStretch()
        b_blank = QPushButton("➕ Thêm tờ trắng")
        b_blank.setToolTip("Tạo 1 tờ A4 trống theo bố cục đang chọn rồi kéo ảnh vào từng ô")
        b_blank.setStyleSheet(btn_style("#555"))
        b_blank.clicked.connect(self._add_blank_sheet)
        lay.addWidget(b_blank)
        self.btn_view = QPushButton("")
        self.btn_view.setStyleSheet(btn_style("#555"))
        self.btn_view.clicked.connect(lambda: self.stack.setCurrentIndex(PAGE_OVERVIEW))
        lay.addWidget(self.btn_view)
        v.addLayout(lay)

        self.setup_info = QLabel("")
        self.setup_info.setStyleSheet("color:#aaa;")
        v.addWidget(self.setup_info)

        self.btn_generate = QPushButton("Tạo tờ A4 →")
        self.btn_generate.setFixedHeight(40)
        self.btn_generate.setEnabled(False)
        self.btn_generate.clicked.connect(self._generate)
        self.btn_generate.setStyleSheet(btn_style(GREEN))
        v.addWidget(self.btn_generate)
        return w

    def _on_pool_changed(self):
        self._update_setup_state()
        if self.stack.currentIndex() == PAGE_EDITOR:
            self._refresh_tray()

    def _update_setup_state(self):
        n = len(self.pool.photos)
        sel = len(self.pool.grid.ordered_rows())
        per = max(1, self._spec.n_slots)
        sheets = (sel + per - 1) // per
        msg = f"Đã chọn {sel}/{n} ảnh · {per} ảnh/tờ → {sheets} tờ A4"
        if sel and sel % per:
            msg += f"  (tờ cuối có {sel % per}/{per} ảnh)"
        self.setup_info.setText(msg)
        self.btn_generate.setEnabled(sel > 0)
        self.btn_view.setText(f"Xem {len(self.items)} tờ đã tạo →")
        self.btn_view.setVisible(bool(self.items))

    def _set_spec(self, spec: sl.SheetSpec, remember: bool = True):
        """Bố cục cho tờ tạo mới (nhớ cho lần mở app sau)."""
        self._spec = spec
        if remember:
            sl.set_last_used(spec)
        for c in self._spec_combos:
            c.set_spec(spec)
        self._update_setup_state()

    def _generate(self):
        chosen = self.pool.ordered_paths()
        if not chosen:
            QMessageBox.warning(
                self, "Chưa chọn ảnh",
                "Hãy bấm chọn ảnh (theo thứ tự) trước khi tạo tờ A4.\nHoặc bấm 'Chọn tất cả'.")
            return
        if self.items:
            c = ask_choice(
                self, "Đã có tờ A4",
                f"Đang có {len(self.items)} tờ A4.\n\n"
                "• Tạo lại: bỏ các tờ hiện có, tạo mới từ ảnh đã chọn.\n"
                "• Thêm vào cuối: giữ các tờ hiện có, thêm tờ mới phía sau.",
                ["Tạo lại", "Thêm vào cuối", "Hủy"], default=1)
            if c == 0:
                self.items = []
            elif c != 1:
                return
        self.items.extend(make_sheets(chosen, self._spec))
        self._set_undo(None)
        self._populate_overview()
        self.stack.setCurrentIndex(PAGE_OVERVIEW)

    def _add_blank_sheet(self):
        self.items.append(new_a4_photo_item(self._spec))
        self._set_undo(None)
        idx = len(self.items) - 1
        self._append_tile(idx)
        self._edit_item(idx)

    # ── trang 1: tổng quan ──────────────────────────────────────────────────
    def _build_overview(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)

        bar = QHBoxLayout()
        back = QPushButton("← Nhập ảnh")
        back.clicked.connect(lambda: self.stack.setCurrentIndex(PAGE_SETUP))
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

        bar2 = QHBoxLayout()
        lbl = QLabel("Tờ mới:")
        lbl.setStyleSheet("color:#ccc;")
        bar2.addWidget(lbl)
        bar2.addWidget(self._spec_combo())
        b_blank = QPushButton("➕ Tờ trắng")
        b_blank.setToolTip("Thêm 1 tờ A4 trống theo bố cục bên cạnh rồi mở để kéo ảnh vào")
        b_blank.setStyleSheet(btn_style("#555"))
        b_blank.clicked.connect(self._add_blank_sheet)
        bar2.addWidget(b_blank)
        bar2.addStretch()
        b_cfg = QPushButton("⚙ Kích thước ảnh trên tờ…")
        b_cfg.setToolTip("Đổi số ảnh / kích thước ảnh / khe / lề cho các tờ đã tạo")
        b_cfg.setStyleSheet(btn_style("#555"))
        b_cfg.clicked.connect(lambda: self._open_layout_dialog(-1))
        bar2.addWidget(b_cfg)
        bar2.addWidget(self._undo_button())
        v.addLayout(bar2)

        self.ov_status = QLabel(
            "Khung vàng = tờ còn ô trống. Bấm vào một tờ để chỉnh ảnh. Kéo ảnh thả lên một tờ "
            "để điền ô trống, thả ra vùng trống để tạo tờ mới.")
        self.ov_status.setStyleSheet("color:#888; font-size:11px;")
        self.ov_status.setWordWrap(True)
        v.addWidget(self.ov_status)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border:none; background:#222; }")
        self.ov_holder = OverviewHolder()
        scroll.setWidget(self.ov_holder)
        install_image_drop([self.ov_holder, scroll.viewport()], self._on_overview_drop)
        v.addWidget(scroll, stretch=1)
        return w

    def _undo_button(self) -> QPushButton:
        b = QPushButton("↶ Hoàn tác bố cục")
        b.setToolTip("Quay lại bố cục trước lần đổi kích thước gần nhất")
        b.setStyleSheet(btn_style("#555"))
        b.clicked.connect(self._undo_layout)
        self._undo_buttons.append(b)
        return b

    def _set_undo(self, snap):
        self._undo = snap
        for b in self._undo_buttons:
            b.setEnabled(snap is not None)

    def _tile_label(self, i: int, item: PtbItem) -> str:
        return f"A4 {i + 1} · {item_spec(item).grid_label()} · {item.filled()}/{len(item.slots)}"

    def _thumb_for(self, item: PtbItem) -> QPixmap:
        w, h = OV_MASTER_W, int(round(OV_MASTER_W * A4_ASPECT))
        img = render_item_scaled(item, (w, h), "PNG")
        if img is None:
            pm = QPixmap(w, h)
            pm.fill(Qt.GlobalColor.darkGray)
            return pm
        pm = QPixmap.fromImage(img)
        if item.is_partial() and item.canvas_size:
            p = QPainter(pm)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            paint_slot_outlines(p, item.windows, item.slots, w / item.canvas_size[0],
                                labels=False, only_empty=True)
            p.end()
        return pm

    def _make_tile(self, i: int) -> OverviewTile:
        tile = OverviewTile(i, aspect=A4_ASPECT)
        tile.activated.connect(self._edit_item)
        tile.enable_file_drop()
        tile.filesDropped.connect(self._on_tile_drop)
        item = self.items[i]
        tile.set_content(self._thumb_for(item), self._tile_label(i, item), item.is_partial())
        return tile

    def _append_tile(self, i: int):
        self.ov_holder.add_tile(self._make_tile(i))
        self.ov_holder.resize_tiles()
        self._update_overview_info()

    def _refresh_tile(self, i: int):
        tiles = self.ov_holder.tiles
        if len(tiles) != len(self.items):
            self._populate_overview()
            return
        if 0 <= i < len(tiles):
            item = self.items[i]
            tiles[i].set_content(self._thumb_for(item), self._tile_label(i, item),
                                 item.is_partial())
            self.ov_holder.resize_tiles()
        self._update_overview_info()

    def _populate_overview(self):
        self.ov_holder.clear_tiles()
        prog = None
        if len(self.items) > 4:
            prog = QProgressDialog("Tạo bản xem trước...", None, 0, len(self.items), self)
            prog.setWindowModality(Qt.WindowModality.WindowModal)
            prog.setMinimumDuration(300)
        for i in range(len(self.items)):
            if prog is not None:
                prog.setValue(i)
                QApplication.processEvents()
            self.ov_holder.add_tile(self._make_tile(i))
        if prog is not None:
            prog.setValue(len(self.items))
        self.ov_holder.resize_tiles()
        self._update_overview_info()

    def _update_overview_info(self):
        n = len(self.items)
        filled = sum(it.filled() for it in self.items)
        total = sum(len(it.slots) for it in self.items)
        self.overview_info.setText(f"{n} tờ A4 · {filled}/{total} ô có ảnh")
        self._update_setup_state()

    def _remember_photos(self, paths):
        """Ảnh đưa vào tờ từ ngoài (thả / dán / chọn file) → thêm vào danh sách ảnh đã nhập
        (để thấy trong dải ảnh bên cạnh tờ). Ảnh đã có trong danh sách thì bỏ qua."""
        have = {_norm(p) for p in self.pool.photos}
        new = []
        for p in paths:
            k = _norm(p)
            if k not in have:
                have.add(k)
                new.append(p)
        if new:
            self.pool.add_paths(new, quiet=True)

    def _on_tile_drop(self, index: int, paths: list, rejected: int = 0):
        if not (0 <= index < len(self.items)):
            return
        if not paths:
            self.ov_status.setText(skipped_text(rejected))
            return
        item = self.items[index]
        used, left = assign_paths(item, paths, 0)
        self._remember_photos(paths)
        self._set_undo(None)
        msg = f"Đã đặt {len(used)} ảnh vào ô trống của A4 {index + 1}."
        if left:
            extra = make_sheets(left, item_spec(item))
            self.items[index + 1:index + 1] = extra
            msg += f" {len(left)} ảnh dư → thêm {len(extra)} tờ mới ngay sau."
            self._populate_overview()
        else:
            self._refresh_tile(index)
        self.ov_status.setText(f"{msg} {skipped_text(rejected)}".strip())

    def _on_overview_drop(self, paths: list, rejected: int):
        if not paths:
            self.ov_status.setText(skipped_text(rejected)
                                   or "Không tìm thấy ảnh hỗ trợ trong mục vừa thả.")
            return
        new = make_sheets(paths, self._spec)
        self.items.extend(new)
        self._remember_photos(paths)
        self._set_undo(None)
        self._populate_overview()
        self.ov_status.setText(f"Đã thêm {len(new)} tờ A4 mới từ {len(paths)} ảnh"
                               f" ({self._spec.summary()}). {skipped_text(rejected)}".strip())

    # ── đổi bố cục ──────────────────────────────────────────────────────────
    def _layout_scopes(self, current: int) -> list[dict]:
        scopes = []
        items = self.items
        if 0 <= current < len(items):
            it = items[current]
            scopes.append(dict(label=f"Chỉ tờ đang sửa (A4 {current + 1})",
                               key=("one", current), spec=item_spec(it), sample=it))
        if items:
            groups: OrderedDict = OrderedDict()
            for i, it in enumerate(items):
                groups.setdefault(sl.spec_signature(item_spec(it)), []).append(i)
            main = max(groups.values(), key=len)
            sample = next((it for it in items if it.filled()), items[0])
            scopes.append(dict(label=f"Tất cả {len(items)} tờ đã tạo", key=("all",),
                               spec=item_spec(items[main[0]]), sample=sample))
            if len(groups) > 1:
                for sig, idxs in groups.items():
                    spec = item_spec(items[idxs[0]])
                    smp = next((items[i] for i in idxs if items[i].filled()), items[idxs[0]])
                    name = f"“{spec.name}” " if spec.id else ""   # preset đã lưu
                    scopes.append(dict(
                        label=(f"Các tờ {name}{spec.summary()} · {spec.spacing_label()}"
                               f" ({len(idxs)} tờ)"),
                        key=("group", sig), spec=spec, sample=smp))
        scopes.append(dict(label="Chỉ các tờ tạo mới sau này", key=None, spec=self._spec,
                           sample=None))
        return scopes

    def _scope_indices(self, key) -> list[int]:
        if key is None:
            return []
        if key[0] == "one":
            return [key[1]]
        if key[0] == "all":
            return list(range(len(self.items)))
        return [i for i, it in enumerate(self.items)
                if sl.spec_signature(item_spec(it)) == key[1]]

    def _open_layout_dialog(self, current: int, for_new: bool = False):
        """current ≥ 0: đang sửa tờ đó (phạm vi mặc định = tờ này); for_new: mở từ trang
        nhập ảnh (phạm vi mặc định = tờ tạo mới)."""
        scopes = self._layout_scopes(current)
        si = len(scopes) - 1 if for_new else 0
        dlg = A4LayoutDialog(self, scopes[si]["spec"], scopes, si)
        accepted = dlg.exec() == QDialog.DialogCode.Accepted
        for c in self._spec_combos:          # preset có thể vừa được lưu / đổi tên / xóa
            c.set_spec(self._spec)
        if not accepted:
            return
        spec = dlg.current_spec()
        key = dlg.scope_key()
        applied = key is None or self._apply_layout(spec, self._scope_indices(key))
        if applied and (key is None or dlg.make_default()):
            self._set_spec(spec)

    def _apply_layout(self, spec: sl.SheetSpec, idxs: list[int]) -> bool:
        """Đổi bố cục các tờ idxs. False nếu người dùng hủy."""
        if not idxs:
            return False
        keep = True
        if len(idxs) == 1:
            i = idxs[0]
            over = len(overflow_slots(self.items[i], spec.n_slots))
            if over:
                c = ask_choice(
                    self, "Bớt số ô trên tờ",
                    f"Tờ A4 {i + 1} có {over} ảnh nằm ngoài {spec.n_slots} ô của bố cục mới.",
                    ["Chuyển sang tờ mới", "Bỏ ảnh dư", "Hủy"], default=0)
                if c not in (0, 1):
                    return False
                keep = c == 0
        current = self.items[self._editing_index] if self._in_editor() else None
        before = len(self.items)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            snap = snapshot_items(self.items, idxs)
            self.items = apply_sheet_spec(self.items, idxs, spec, keep_overflow=keep)
        finally:
            QApplication.restoreOverrideCursor()
        self._set_undo(snap)
        msg = f"Đã đổi {len(idxs)} tờ sang bố cục {spec.summary()}."
        if len(self.items) > before:
            msg += f" Thêm {len(self.items) - before} tờ cho ảnh dư."
        elif len(self.items) < before:
            msg += f" Còn {len(self.items)} tờ (ảnh được dồn lại)."
        self._after_items_changed(current, msg)
        return True

    def _undo_layout(self):
        if self._undo is None:
            return
        current = self.items[self._editing_index] if self._in_editor() else None
        self.items = restore_snapshot(self._undo)
        self._set_undo(None)
        self._after_items_changed(current, "Đã hoàn tác lần đổi bố cục gần nhất.")

    def _after_items_changed(self, current: PtbItem | None, msg: str):
        """Đang sửa 1 tờ → nạp lại editor (hoặc rời editor nếu tờ không còn) TRƯỚC, rồi mới
        dựng lại tổng quan: hộp tiến trình của tổng quan chạy vòng sự kiện, canvas không được
        còn giữ ô cũ (vd tiến độ làm nét AI tới đúng lúc đó → vẽ ô không còn tồn tại)."""
        if current is not None:
            if current in self.items:
                self._edit_item(self.items.index(current))
                self.editor.show_notice(msg)
            else:
                self._leave_editor()
                self.stack.setCurrentIndex(PAGE_OVERVIEW)
        self._populate_overview()
        self.ov_status.setText(msg)

    # ── trang 2: sửa 1 tờ ───────────────────────────────────────────────────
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
        b_add = QPushButton("📂 Thêm ảnh vào ô trống")
        b_add.setToolTip("Chọn ảnh từ máy, điền lần lượt vào các ô còn trống của tờ này")
        b_add.setStyleSheet(btn_style(ACCENT))
        b_add.clicked.connect(self._pick_into_sheet)
        bar.addWidget(b_add)
        b_cfg = QPushButton("⚙ Kích thước tờ này…")
        b_cfg.setStyleSheet(btn_style("#555"))
        b_cfg.clicked.connect(lambda: self._open_layout_dialog(self._editing_index))
        bar.addWidget(b_cfg)
        bar.addWidget(self._undo_button())
        b_del = QPushButton("🗑 Xóa tờ A4")
        b_del.clicked.connect(self._delete_current_sheet)
        b_del.setStyleSheet(btn_style("#a33"))
        bar.addWidget(b_del)
        v.addLayout(bar)

        side_w = QWidget()
        side = QVBoxLayout(side_w)
        side.setContentsMargins(0, 0, 0, 0)
        side.setSpacing(4)
        self.tray_caption = QLabel("Ảnh đã nhập")
        self.tray_caption.setStyleSheet("color:#ccc; font-size:12px; font-weight:bold;")
        side.addWidget(self.tray_caption)
        self.tray = PhotoTray()
        self.tray.photoActivated.connect(self._on_tray_activated)
        side.addWidget(self.tray, stretch=1)
        tip = QLabel("Kéo ảnh vào ô · double-click = đặt vào ô đang chọn · số trên ảnh = "
                     "số lần đã dùng. Kéo mép phải của dải để phóng to / thu nhỏ ảnh.")
        tip.setStyleSheet("color:#777; font-size:11px;")
        tip.setWordWrap(True)
        side.addWidget(tip)
        # bề rộng dải do PhotoTray quyết định (4 ảnh / hàng, tối thiểu MIN_WIDTH); 2 nhãn chỉ
        # co / xuống dòng theo — sizeHint QLabel word-wrap ~440px sẽ làm splitter mở dải quá to
        for lbl in (self.tray_caption, tip):
            lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

        self.editor = StripEditor(allow_region_edit=False, default_bg="#808080",
                                  focus_on_click=True)
        self.editor.photosChanged.connect(self._on_editor_photos_changed)
        self.editor.photosPlaced.connect(self._remember_photos)
        self.editor.leftoverPhotos.connect(self._on_editor_leftover)
        # chỉnh khung cắt sau khi đổi bố cục → hoàn tác bố cục không còn an toàn
        self.editor.slotEdited.connect(lambda: self._set_undo(None))

        # dải ảnh | tờ đang sửa. Dải 4 ảnh / hàng, tự rộng ≈ nửa chiều cao; người dùng kéo
        # tay cầm → giữ bề rộng đó (trong phiên làm việc), không tự chỉnh nữa
        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)
        split.setHandleWidth(8)
        split.setStyleSheet("QSplitter::handle { background:transparent; }"
                            "QSplitter::handle:hover { background:#0078d455; }")
        split.addWidget(side_w)
        split.addWidget(self.editor)
        split.setStretchFactor(0, 0)       # phóng to cửa sổ → phần tờ rộng ra, dải giữ nguyên
        split.setStretchFactor(1, 1)
        self._tray_split = split
        self._tray_user_sized = False
        split.splitterMoved.connect(self._on_tray_dragged)
        self.tray.fitWidthChanged.connect(self._fit_tray_width)
        v.addWidget(split, stretch=1)
        return w

    def _on_tray_dragged(self, *_):
        self._tray_user_sized = True

    def _fit_tray_width(self, width: int):
        """Dải ảnh đổi chiều cao → đặt lại bề rộng mặc định `PhotoTray.fit_width` (tối đa 40%
        bề ngang), trừ khi người dùng đã tự kéo. setSizes không phát splitterMoved."""
        sizes = self._tray_split.sizes()
        total = sum(sizes)
        if self._tray_user_sized or total <= 0:
            return
        width = min(width, total * 2 // 5)
        if abs(sizes[0] - width) > 2:
            self._tray_split.setSizes([width, total - width])

    def _in_editor(self) -> bool:
        return (self.stack.currentIndex() == PAGE_EDITOR
                and 0 <= self._editing_index < len(self.items))

    def _usage_counts(self) -> dict[str, int]:
        used = Counter(_norm(s.path) for it in self.items for s in it.slots if s.path)
        return {p: used.get(_norm(p), 0) for p in self.pool.photos}

    def _refresh_tray(self):
        self.tray.set_photos(self.pool.photos,
                             [self.pool.icon(r) for r in range(len(self.pool.photos))])
        self.tray.set_usage(self._usage_counts())
        self.tray_caption.setText(f"Ảnh đã nhập ({len(self.pool.photos)})")

    def _edit_item(self, index: int):
        if not (0 <= index < len(self.items)):
            return
        self._editing_index = index
        item = self.items[index]
        self.editor_title.setText(f"Đang sửa tờ A4 {index + 1} · {item_spec(item).summary()}")
        self.editor.load_item(item)
        if len(item.slots) == 1:
            self.editor.canvas.select_slot(0)      # tờ 1 ảnh: thả / dán vào ngay ô đó
        self._refresh_tray()
        self.stack.setCurrentIndex(PAGE_EDITOR)

    def _leave_editor(self):
        self.editor.clear()
        self._editing_index = -1

    def _back_to_overview(self):
        idx = self._editing_index
        self._leave_editor()
        self._refresh_tile(idx)
        self.stack.setCurrentIndex(PAGE_OVERVIEW)

    def _on_editor_photos_changed(self):
        item = self.editor.canvas.item
        if item is None:
            return
        self._set_undo(None)
        self.tray.set_usage(self._usage_counts())
        idx = self._editing_index
        if 0 <= idx < len(self.items):
            self.editor_title.setText(
                f"Đang sửa tờ A4 {idx + 1} · {item_spec(item).summary()}")

    def _on_editor_leftover(self, paths: list):
        self._remember_photos(paths)
        self.editor.show_notice(
            f"Còn {len(paths)} ảnh chưa đặt — tờ đã hết ô trống. Ảnh đã được thêm vào dải "
            "ảnh bên trái để dùng cho tờ khác.")

    def _on_tray_activated(self, path: str):
        if path:
            self.editor.place_photos([path], self.editor.canvas.selected)

    def _pick_into_sheet(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Chọn ảnh điền vào ô trống", last_photo_dir(), IMAGE_FILE_FILTER)
        if not paths:
            return
        remember_photo_dir(paths[0])
        self.editor.place_photos(paths, -1)

    def _delete_current_sheet(self):
        idx = self._editing_index
        if not (0 <= idx < len(self.items)):
            return
        if ask_choice(self, "Xóa tờ A4", f"Xóa tờ A4 {idx + 1} khỏi danh sách?",
                      ["Xóa", "Hủy"], default=1) != 0:
            return
        self.items.pop(idx)
        self._set_undo(None)
        self._leave_editor()
        self._populate_overview()
        self.stack.setCurrentIndex(PAGE_OVERVIEW if self.items else PAGE_SETUP)

    # ── xuất ────────────────────────────────────────────────────────────────
    def _items_to_export(self) -> list[PtbItem] | None:
        if not self.items:
            return None
        empty = sum(1 for it in self.items if it.filled() == 0)
        if not empty:
            return list(self.items)
        if empty == len(self.items):
            QMessageBox.information(self, "Chưa có ảnh", "Các tờ A4 đều chưa có ảnh nào.")
            return None
        c = ask_choice(self, "Có tờ trống",
                       f"Có {empty} tờ A4 chưa có ảnh nào. Bỏ qua các tờ này khi xuất?",
                       ["Bỏ qua tờ trống", "Vẫn xuất cả tờ trống", "Hủy"], default=0)
        if c == 0:
            return [it for it in self.items if it.filled()]
        if c == 1:
            return list(self.items)
        return None

    def _export_all(self):
        items = self._items_to_export()
        if not items:
            return
        folder = QFileDialog.getExistingDirectory(
            self, "Chọn thư mục lưu", OUTPUT_DIR if os.path.isdir(OUTPUT_DIR) else BASE)
        if not folder:
            return
        saved, failed = export_numbered(self, items, folder, "A4",
                                        self.batch_fmt.currentText(), "A4")
        msg = f"Đã xuất {saved}/{len(items)} tờ A4 ({A4_PHOTO_DPI} DPI) vào:\n{folder}"
        if failed:
            msg += f"\n\nLỗi: {', '.join(failed)}"
        QMessageBox.information(self, "Hoàn tất", msg)

    def _export_pdf(self):
        items = self._items_to_export()
        if not items:
            return
        slugs = {item_spec(it).slug() for it in items}
        name = (slugs.pop() if len(slugs) == 1 else "a4") + ".pdf"
        default = unique_path(os.path.join(OUTPUT_DIR if os.path.isdir(OUTPUT_DIR) else BASE,
                                           name))
        path, _ = QFileDialog.getSaveFileName(self, "Lưu PDF A4", default, "PDF (*.pdf)")
        if not path:
            return
        prog = QProgressDialog("Đang tạo PDF...", "Huỷ", 0, len(items), self)
        prog.setWindowModality(Qt.WindowModality.WindowModal)
        prog.setMinimumDuration(0)
        try:
            n_pages = self._write_pdf(path, items, prog)
        except Exception as e:
            prog.close()
            QMessageBox.critical(self, "Lỗi", f"Không tạo được PDF:\n{e}")
            return
        prog.setValue(len(items))
        QMessageBox.information(
            self, "Hoàn tất",
            f"Đã tạo PDF: {n_pages} trang A4.\n{path}\n\n"
            "⚠ Khi in: chọn tỉ lệ 100% / \"Actual size\" (KHÔNG \"Fit to page\") "
            "để kích thước cắt chính xác.")

    @staticmethod
    def _write_pdf(path: str, items: list[PtbItem], progress: QProgressDialog) -> int:
        writer, painter = open_a4_pdf(path, A4_PHOTO_DPI)
        pages = 0
        try:
            for i, item in enumerate(items):
                if progress.wasCanceled():
                    break
                progress.setValue(i)
                QApplication.processEvents()
                img = render_item(item, "JPG")
                if img is None:
                    continue
                if pages:
                    writer.newPage()          # chỉ sang trang khi có nội dung để vẽ
                painter.drawImage(QRectF(0, 0, img.width(), img.height()), img)
                pages += 1
        finally:
            painter.end()
        return pages
