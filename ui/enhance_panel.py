"""
enhance_panel.py — Mục "LÀM NÉT (AI)" trên thanh bên phải của StripEditor.

Gồm: trạng thái độ nét của ô đang chọn, mức Nhẹ/Mạnh, nút làm nét ô này / cả trang,
thanh tiến trình + Hủy, ô "Dùng bản làm nét", nút so sánh chia đôi, xóa cache.
Chạy AI qua `ui/enhance_runner.EnhanceQueue`; logic ảnh ở `enhance.py`.
StripEditor gọi `on_item_loaded()` khi nạp item và `on_slot_selected(idx)` khi đổi ô.
"""
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox,
    QProgressBar, QCheckBox, QMessageBox,
)
from PyQt6.QtCore import pyqtSignal

import enhance
from constants import ACCENT
from models import slot_print_factor
from ui.helpers import btn_style, combo_style
from ui.enhance_runner import EnhanceQueue, SKIPPED

_OK, _WARN, _BAD = "#4caf50", "#f0b429", "#ff6b6b"


class EnhancePanel(QWidget):
    itemChanged = pyqtSignal()       # ảnh của item đổi (để mode cập nhật thumbnail nếu cần)

    def __init__(self, canvas, parent=None):
        super().__init__(parent)
        self.canvas = canvas
        self.queue = EnhanceQueue(self)
        self.queue.jobStarted.connect(self._on_job_started)
        self.queue.progress.connect(self._on_progress)
        self.queue.slotDone.connect(self._on_slot_done)
        self.queue.slotFailed.connect(self._on_slot_failed)
        self.queue.allDone.connect(self._on_all_done)
        self.canvas.compareChanged.connect(self._sync_compare_btn)
        self._errors: list[str] = []
        self._job_i = 0
        self._job_n = 1

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)

        self.lbl_status = QLabel("")
        self.lbl_status.setWordWrap(True)
        self.lbl_status.setStyleSheet("font-size:14px;")
        v.addWidget(self.lbl_status)

        lv = QHBoxLayout()
        lv.addWidget(QLabel("Mức làm nét"))
        lv.addStretch()
        self.level = QComboBox()
        for key in ("light", "strong"):
            self.level.addItem(enhance.LEVEL_LABELS[key], key)
        self.level.setCurrentIndex(1)
        self.level.setToolTip("Nhẹ: giữ ảnh giống gốc hơn (trộn 50%) · Mạnh: nét tối đa")
        self.level.setStyleSheet(combo_style(font_size="15px"))
        self.level.setFixedWidth(110)
        lv.addWidget(self.level)
        v.addLayout(lv)

        row = QVBoxLayout()
        row.setSpacing(6)
        self.btn_one = QPushButton("✨ Làm nét ô này")
        self.btn_one.clicked.connect(self._enhance_selected)
        self.btn_all = QPushButton("✨ Làm nét cả trang")
        self.btn_all.setToolTip("Làm nét các ảnh còn thiếu độ phân giải trên tờ/strip này")
        self.btn_all.clicked.connect(self._enhance_page)
        for b in (self.btn_one, self.btn_all):
            b.setStyleSheet(btn_style(ACCENT))
            row.addWidget(b)
        v.addLayout(row)

        # tiến trình (ẩn khi rảnh)
        self.prog_box = QWidget()
        pb = QVBoxLayout(self.prog_box)
        pb.setContentsMargins(0, 0, 0, 0)
        pb.setSpacing(4)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(10)
        self.bar.setStyleSheet(
            "QProgressBar { background:#3a3a3a; border:none; border-radius:5px; }"
            "QProgressBar::chunk { background:#0078d4; border-radius:5px; }")
        pb.addWidget(self.bar)
        prow = QHBoxLayout()
        self.lbl_prog = QLabel("")
        self.lbl_prog.setStyleSheet("font-size:13px; color:#bbb;")
        prow.addWidget(self.lbl_prog, stretch=1)
        self.btn_cancel = QPushButton("Hủy")
        self.btn_cancel.setStyleSheet(btn_style("#a33"))
        self.btn_cancel.clicked.connect(self.queue.cancel)
        prow.addWidget(self.btn_cancel)
        pb.addLayout(prow)
        self.prog_box.setVisible(False)
        v.addWidget(self.prog_box)

        self.chk_use = QCheckBox("Dùng bản làm nét")
        self.chk_use.setStyleSheet("font-size:15px; color:#ddd;")
        self.chk_use.toggled.connect(self._on_use_toggled)
        v.addWidget(self.chk_use)

        self.btn_compare = QPushButton("⇆ So sánh gốc / làm nét")
        self.btn_compare.setCheckable(True)
        self.btn_compare.setToolTip("Chia đôi khung xem: trái ảnh gốc, phải ảnh đã làm nét")
        self.btn_compare.setStyleSheet(
            btn_style("#555") + "QPushButton:checked { background:#0078d4; }")
        self.btn_compare.toggled.connect(self.canvas.set_compare)
        v.addWidget(self.btn_compare)

        self.btn_clear = QPushButton("🗑 Xóa cache làm nét")
        self.btn_clear.setStyleSheet(btn_style("#3a3a3a"))
        self.btn_clear.clicked.connect(self._clear_cache)
        v.addWidget(self.btn_clear)

        self._engine_ok = enhance.available()
        self.refresh()

    # ── trạng thái ───────────────────────────────────────────────────────────
    def _selected_slot(self):
        item, idx = self.canvas.item, self.canvas.selected
        if item is None or not (0 <= idx < len(item.slots)) or not item.slots[idx].path:
            return None, -1
        return item.slots[idx], idx

    def _orig_size(self, path: str):
        return enhance.image_size(path)          # frame_utils cache theo (đường dẫn, mtime)

    def slot_factor(self, idx: int) -> float | None:
        """Hệ số ảnh GỐC bị phóng khi in trong ô idx (None nếu không đọc được).
        Tờ A4 tính cả giới hạn giải mã khi xuất (models.slot_print_factor)."""
        return slot_print_factor(self.canvas.item, idx)

    def refresh(self):
        """Cập nhật nhãn trạng thái + bật/tắt nút theo ô đang chọn."""
        slot, idx = self._selected_slot()
        busy = self.queue.busy()
        has_item = self.canvas.item is not None
        if not self._engine_ok:
            self.lbl_status.setText(
                f"<span style='color:{_WARN}'>Chưa có engine AI.</span> Đặt thư mục "
                "<b>tools/realesrgan</b> cạnh phần mềm (xem hướng dẫn trong AGENTS.md).")
        elif slot is None:
            self.lbl_status.setText("<span style='color:#999'>Chọn một ô có ảnh để xem độ nét.</span>")
        else:
            self.lbl_status.setText(self._status_html(slot, idx))
        self.btn_one.setEnabled(self._engine_ok and slot is not None)
        self.btn_all.setEnabled(self._engine_ok and has_item)
        self.chk_use.blockSignals(True)
        self.chk_use.setEnabled(slot is not None and bool(slot.enhanced_path))
        self.chk_use.setChecked(bool(slot and slot.enhanced_path and slot.use_enhanced))
        self.chk_use.blockSignals(False)
        self.btn_compare.setEnabled(has_item)
        self.btn_clear.setEnabled(not busy)

    def _status_html(self, slot, idx: int) -> str:
        sz = self._orig_size(slot.path)
        size_txt = f"{sz[0]}×{sz[1]}" if sz else "?"
        if slot.is_enhanced():
            lv = enhance.LEVEL_LABELS.get(slot.enhance_level, "")
            return (f"<span style='color:{_OK}'>✔ Đã làm nét AI ({lv})</span><br>"
                    f"<span style='color:#999'>Ảnh gốc {size_txt}</span>")
        f = self.slot_factor(idx)
        if f is None:
            return f"Ảnh gốc {size_txt}"
        if f <= enhance.FACTOR_OK:
            color, note = _OK, "đủ nét để in"
        elif f <= enhance.FACTOR_WARN:
            color, note = _WARN, "nên làm nét"
        else:
            color, note = _BAD, "ảnh nhỏ, rất nên làm nét"
        return (f"Ảnh gốc {size_txt}<br><span style='color:{color}'>"
                f"In bị phóng ×{f:.1f} → {note}</span>")

    # ── hành động ────────────────────────────────────────────────────────────
    def _level(self) -> str:
        return self.level.currentData()

    def _enhance_selected(self):
        slot, _ = self._selected_slot()
        if slot is not None:
            self._run([slot])

    def _enhance_page(self):
        item = self.canvas.item
        if item is None:
            return
        level = self._level()
        todo, enough = [], []
        for i, s in enumerate(item.slots):
            if not s.path or (s.enhanced_path and s.enhance_level == level and s.use_enhanced):
                continue
            f = self.slot_factor(i)
            (todo if f is None or f > enhance.FACTOR_OK else enough).append(s)
        if not todo:
            if not enough:
                msg = ("Trang này chưa có ảnh nào." if item.filled() == 0
                       else "Mọi ảnh trên trang đã được làm nét.")
                QMessageBox.information(self, "Làm nét", msg)
                return
            if QMessageBox.question(
                self, "Làm nét cả trang",
                f"{len(enough)} ảnh còn lại đã đủ nét để in.\nVẫn làm nét tất cả?",
            ) != QMessageBox.StandardButton.Yes:
                return
            todo = enough
        self._run(todo)

    def _run(self, slots: list):
        if not self.queue.busy():
            self._errors = []
        for s in slots:
            idx = self._slot_index(s)
            if idx >= 0:
                self.canvas.mark_busy(idx)
        self.canvas._render()
        # hiện tiến trình TRƯỚC khi start: ảnh có sẵn trong cache xong ngay (đồng bộ)
        # và allDone sẽ ẩn lại — đặt sau start thì thanh bị kẹt hiển thị.
        self.prog_box.setVisible(True)
        self.queue.start(slots, self._level())
        self.refresh()

    def _on_use_toggled(self, on: bool):
        slot, idx = self._selected_slot()
        if slot is None:
            return
        slot.use_enhanced = on
        self.canvas.reload_slot_image(idx)
        self.refresh()
        self.itemChanged.emit()

    def _clear_cache(self):
        if QMessageBox.question(
            self, "Xóa cache làm nét",
            "Xóa toàn bộ ảnh đã làm nét lưu trên máy?\n"
            "Các ô đang dùng bản làm nét sẽ quay về ảnh gốc.",
        ) != QMessageBox.StandardButton.Yes:
            return
        n = enhance.clear_cache()
        if self.canvas.item is not None:
            for i in range(len(self.canvas.item.slots)):
                self.canvas.reload_slot_image(i)
        self.refresh()
        QMessageBox.information(self, "Đã xóa", f"Đã xóa {n} ảnh trong cache.")

    # ── tín hiệu từ hàng đợi ─────────────────────────────────────────────────
    def _slot_index(self, slot) -> int:
        item = self.canvas.item
        if item is None:
            return -1
        for i, s in enumerate(item.slots):
            if s is slot:
                return i
        return -1

    def _on_job_started(self, slot, i: int, n: int):
        self._job_i, self._job_n = i, max(1, n)
        self.lbl_prog.setText(f"Ảnh {i + 1}/{n} · đang chuẩn bị…")
        self.bar.setValue(int(1000 * i / self._job_n))

    def _on_progress(self, slot, pct: float):
        self.lbl_prog.setText(f"Ảnh {self._job_i + 1}/{self._job_n} · {pct:.0f}%")
        self.bar.setValue(int(1000 * (self._job_i + pct / 100.0) / self._job_n))
        idx = self._slot_index(slot)
        if idx >= 0:
            self.canvas.set_busy(idx, pct)

    def _on_slot_done(self, slot):
        idx = self._slot_index(slot)
        if idx >= 0:
            self.canvas.clear_busy(idx)
            self.canvas.reload_slot_image(idx)
        self.refresh()
        self.itemChanged.emit()

    def _on_slot_failed(self, slot, msg: str):
        idx = self._slot_index(slot)
        if idx >= 0:
            if msg == SKIPPED and any(s is slot for s in self.queue.pending_slots()):
                self.canvas.set_busy(idx, -1)   # ảnh mới của ô vẫn đang chờ làm nét
            else:
                self.canvas.set_busy(idx, None)
        if msg not in ("Đã hủy", SKIPPED):
            self._errors.append(f"Ô {idx + 1}: {msg}" if idx >= 0 else msg)

    def _on_all_done(self, ok: int, fail: int, cancelled: bool):
        self.prog_box.setVisible(False)
        self.canvas.clear_busy()
        self.canvas._render()
        self.refresh()
        if self._errors:
            QMessageBox.warning(self, "Làm nét chưa xong",
                                f"Làm nét xong {ok} ảnh, lỗi {len(self._errors)} ảnh:\n\n"
                                + "\n".join(self._errors[:6]))

    def _sync_compare_btn(self, on: bool):
        self.btn_compare.blockSignals(True)
        self.btn_compare.setChecked(on)
        self.btn_compare.blockSignals(False)

    # ── gọi từ StripEditor ───────────────────────────────────────────────────
    def on_item_loaded(self):
        """Item mới nạp: đánh dấu lại các ô của item này còn trong hàng đợi."""
        item = self.canvas.item
        if item is not None and self.queue.busy():
            for s in self.queue.pending_slots():
                idx = self._slot_index(s)
                if idx >= 0:
                    self.canvas.mark_busy(idx)
            self.canvas._render()
        self.refresh()

    def on_slot_selected(self, idx: int):
        self.refresh()
