"""
a4_layout_dialog.py — Cài đặt kích thước ảnh trên tờ A4 ("Ghép ảnh bo góc").

    SheetSpecCombo   QComboBox chọn bố cục (preset có sẵn + preset người dùng + "Tùy chỉnh")
    A4LayoutDialog   form hàng/cột, rộng/cao ảnh, khe, lề + xem trước trực tiếp + kiểm tra
                     hợp lệ + lưu / đổi tên / xóa preset + chọn phạm vi áp dụng.

Logic hình học / kho preset ở `sheet_layout.py`; áp bố cục cho tờ ở `models.apply_sheet_spec`.
Xem trước dùng BẢN SAO các ô của tờ mẫu (`models.retarget_sheet` trên bản sao) → bấm Hủy
không làm đổi tờ thật.
"""
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton,
    QComboBox, QDoubleSpinBox, QSpinBox, QCheckBox, QMessageBox, QSizePolicy,
    QAbstractSpinBox,
)
from PyQt6.QtCore import Qt, QLocale, QTimer, QRectF, pyqtSignal
from PyQt6.QtGui import QPixmap, QPainter, QColor, QPen

import sheet_layout as sl
from constants import GREEN, A4_W_MM, A4_H_MM, A4_PHOTO_DPI, A4_SAFE_MARGIN_MM
from models import (
    PtbItem, render_item_scaled, retarget_sheet, new_a4_photo_item, overflow_slots,
)
from ui.helpers import btn_style, combo_style, ask_text, ask_choice
from ui.strip_canvas import paint_slot_outlines

CUSTOM_NAME = "Tùy chỉnh"


def spec_label(spec: sl.SheetSpec) -> str:
    if spec.id and sl.find_spec(spec.id) is not None:
        return f"{'🔒 ' if spec.builtin else ''}{spec.name} — {spec.summary()}"
    return f"{CUSTOM_NAME} — {spec.summary()}"


def _matching_preset(spec: sl.SheetSpec) -> sl.SheetSpec | None:
    """Preset (cùng id nếu có) có hình học trùng spec."""
    found = sl.find_spec(spec.id) if spec.id else None
    if found is not None and sl.same_geometry(found, spec):
        return found
    return None


class SheetSpecCombo(QComboBox):
    """Chọn bố cục tờ A4. Phát specChosen(SheetSpec) khi người dùng chọn."""
    specChosen = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(combo_style())
        self.setMinimumWidth(280)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.activated.connect(lambda i: self.specChosen.emit(self.itemData(i)))
        self.set_spec(sl.DEFAULT_SPEC)

    def set_spec(self, spec: sl.SheetSpec):
        """Dựng lại danh sách (preset có thể vừa đổi) và chọn `spec`."""
        self.blockSignals(True)
        self.clear()
        match = _matching_preset(spec)
        if match is None:
            self.addItem(spec_label(spec.with_(id="")), spec.with_(id="", name=CUSTOM_NAME))
        for s in sl.all_specs():
            self.addItem(spec_label(s), s)
        idx = 0
        if match is not None:
            idx = next(i for i in range(self.count()) if self.itemData(i).id == match.id)
        self.setCurrentIndex(idx)
        self.blockSignals(False)

    def current_spec(self) -> sl.SheetSpec:
        return self.itemData(self.currentIndex()) or sl.DEFAULT_SPEC


class _MmSpin(QDoubleSpinBox):
    """Ô nhập mm: 1 chữ số thập phân, nhận cả dấu ',' (máy cài tiếng Việt) lẫn '.'."""

    def __init__(self, lo: float, hi: float):
        super().__init__()
        self.setLocale(QLocale.c())
        self.setDecimals(1)
        self.setRange(lo, hi)
        self.setSingleStep(0.5)
        self.setSuffix(" mm")
        self.setKeyboardTracking(False)
        self.setStyleSheet(combo_style())
        self.setFixedWidth(110)

    def validate(self, text, pos):
        return super().validate(text.replace(",", "."), pos)

    def valueFromText(self, text):
        return super().valueFromText(text.replace(",", "."))


def _int_spin(lo: int, hi: int) -> QSpinBox:
    sp = QSpinBox()
    sp.setRange(lo, hi)
    sp.setKeyboardTracking(False)
    sp.setStyleSheet(combo_style())
    sp.setFixedWidth(70)
    return sp


def _section(title: str) -> QLabel:
    lbl = QLabel(title)
    lbl.setStyleSheet("color:#9a9a9a; font-weight:bold; margin-top:8px;")
    return lbl


class A4LayoutDialog(QDialog):
    """scopes: list dict {label, key, spec, sample} — phạm vi áp dụng. Chọn phạm vi khi
    chưa sửa gì → nạp bố cục + tờ mẫu của phạm vi đó. key = None → "chỉ cho tờ tạo mới"."""

    PREVIEW_W = 330

    def __init__(self, parent, spec: sl.SheetSpec, scopes: list[dict], scope_index: int = 0,
                 default_checked: bool = False):
        super().__init__(parent)
        self.setWindowTitle("Kích thước ảnh trên tờ A4")
        self.setStyleSheet("QDialog { background:#1e1e1e; } QLabel { color:#ddd; }"
                           "QCheckBox { color:#ddd; }")
        self._scopes = scopes
        self._user_default = default_checked   # lựa chọn của người dùng cho chk_default
        self._base = spec
        self._sample: PtbItem | None = None
        self._dirty = False
        self._loading = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self._render_preview)

        root = QHBoxLayout(self)
        root.setSpacing(16)
        form = QVBoxLayout()
        form.setSpacing(6)
        root.addLayout(form, stretch=1)

        # preset
        form.addWidget(_section("Bố cục / preset"))
        self.combo = SheetSpecCombo()
        self.combo.specChosen.connect(self._on_preset_chosen)
        form.addWidget(self.combo)
        prow = QHBoxLayout()
        self.btn_save = QPushButton("💾 Lưu thành preset…")
        self.btn_save.clicked.connect(self._save_preset)
        self.btn_rename = QPushButton("✏ Đổi tên")
        self.btn_rename.clicked.connect(self._rename_preset)
        self.btn_delete = QPushButton("🗑 Xóa")
        self.btn_delete.clicked.connect(self._delete_preset)
        for b in (self.btn_save, self.btn_rename, self.btn_delete):
            b.setStyleSheet(btn_style("#555"))
            prow.addWidget(b)
        prow.addStretch()
        form.addLayout(prow)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        r = 0
        grid.addWidget(_section("Lưới ảnh"), r, 0, 1, 4)
        r += 1
        self.sp_rows = _int_spin(1, sl.MAX_GRID)
        self.sp_cols = _int_spin(1, sl.MAX_GRID)
        grid.addWidget(QLabel("Số hàng"), r, 0)
        grid.addWidget(self.sp_rows, r, 1)
        grid.addWidget(QLabel("Số cột"), r, 2)
        grid.addWidget(self.sp_cols, r, 3)
        r += 1
        grid.addWidget(_section("Kích thước mỗi ảnh"), r, 0, 1, 4)
        r += 1
        self.sp_w = _MmSpin(sl.MIN_CELL_MM, A4_W_MM)
        self.sp_h = _MmSpin(sl.MIN_CELL_MM, A4_H_MM)
        grid.addWidget(QLabel("Rộng"), r, 0)
        grid.addWidget(self.sp_w, r, 1)
        grid.addWidget(QLabel("Cao"), r, 2)
        grid.addWidget(self.sp_h, r, 3)
        r += 1
        self.chk_ratio = QCheckBox("Giữ tỉ lệ rộng / cao")
        grid.addWidget(self.chk_ratio, r, 0, 1, 2)
        self.btn_fill = QPushButton("⤢ Lấp đầy tờ")
        self.btn_fill.setToolTip("Phóng ảnh lớn nhất vừa tờ với số hàng/cột và khe hiện tại "
                                 f"(lề tự căn giữa: chừa {sl.fmt_mm(A4_SAFE_MARGIN_MM)} mm an toàn)")
        self.btn_fill.setStyleSheet(btn_style("#555"))
        self.btn_fill.clicked.connect(self._fill_page)
        grid.addWidget(self.btn_fill, r, 2, 1, 2)
        r += 1
        grid.addWidget(_section("Khe giữa các ảnh"), r, 0, 1, 4)
        r += 1
        self.sp_gx = _MmSpin(0.0, A4_W_MM)
        self.sp_gy = _MmSpin(0.0, A4_H_MM)
        grid.addWidget(QLabel("Ngang"), r, 0)
        grid.addWidget(self.sp_gx, r, 1)
        grid.addWidget(QLabel("Dọc"), r, 2)
        grid.addWidget(self.sp_gy, r, 3)
        r += 1
        self.btn_tight = QPushButton("Sát nhau (không viền, khe 0 mm)")
        self.btn_tight.setStyleSheet(btn_style("#555"))
        self.btn_tight.clicked.connect(self._tight)
        grid.addWidget(self.btn_tight, r, 0, 1, 4)
        r += 1
        grid.addWidget(_section("Lề tờ giấy"), r, 0, 1, 4)
        r += 1
        self.chk_center = QCheckBox("Tự căn giữa lưới ảnh trên tờ")
        grid.addWidget(self.chk_center, r, 0, 1, 4)
        r += 1
        self.sp_mx = _MmSpin(0.0, A4_W_MM)
        self.sp_my = _MmSpin(0.0, A4_H_MM)
        grid.addWidget(QLabel("Lề trái"), r, 0)
        grid.addWidget(self.sp_mx, r, 1)
        grid.addWidget(QLabel("Lề trên"), r, 2)
        grid.addWidget(self.sp_my, r, 3)
        form.addLayout(grid)

        self.lbl_info = QLabel("")
        self.lbl_info.setWordWrap(True)
        self.lbl_info.setStyleSheet("color:#aaa; font-size:12px; margin-top:6px;")
        form.addWidget(self.lbl_info)
        self.lbl_msgs = QLabel("")
        self.lbl_msgs.setWordWrap(True)
        self.lbl_msgs.setTextFormat(Qt.TextFormat.RichText)
        form.addWidget(self.lbl_msgs)

        form.addWidget(_section("Áp dụng cho"))
        self.scope = QComboBox()
        self.scope.setStyleSheet(combo_style())
        for sc in scopes:
            self.scope.addItem(sc["label"])
        self.scope.setCurrentIndex(max(0, min(scope_index, len(scopes) - 1)))
        self.scope.currentIndexChanged.connect(self._on_scope_changed)
        form.addWidget(self.scope)
        self.chk_default = QCheckBox("Dùng làm bố cục mặc định khi tạo tờ mới")
        self.chk_default.setChecked(default_checked)
        form.addWidget(self.chk_default)
        form.addStretch()

        brow = QHBoxLayout()
        brow.addStretch()
        self.btn_ok = QPushButton("Áp dụng")
        self.btn_ok.setStyleSheet(btn_style(GREEN))
        self.btn_ok.clicked.connect(self.accept)     # KHÔNG setDefault: xem keyPressEvent
        cancel = QPushButton("Hủy")
        cancel.setStyleSheet(btn_style("#555"))
        cancel.clicked.connect(self.reject)
        brow.addWidget(self.btn_ok)
        brow.addWidget(cancel)
        form.addLayout(brow)

        # xem trước
        pv = QVBoxLayout()
        cap = QLabel("Xem trước (tờ A4)")
        cap.setStyleSheet("color:#9a9a9a; font-weight:bold;")
        pv.addWidget(cap)
        self.preview = QLabel()
        ph = int(self.PREVIEW_W * A4_H_MM / A4_W_MM)
        self.preview.setFixedSize(self.PREVIEW_W, ph)
        self.preview.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        pv.addWidget(self.preview)
        self.lbl_preview_note = QLabel("")
        self.lbl_preview_note.setWordWrap(True)
        self.lbl_preview_note.setFixedWidth(self.PREVIEW_W)
        self.lbl_preview_note.setStyleSheet("color:#888; font-size:11px;")
        self.lbl_preview_note.setMinimumHeight(48)
        pv.addWidget(self.lbl_preview_note)
        pv.addStretch()
        root.addLayout(pv)

        for w in (self.sp_rows, self.sp_cols, self.sp_w, self.sp_h, self.sp_gx, self.sp_gy,
                  self.sp_mx, self.sp_my):
            w.valueChanged.connect(self._on_field_changed)
        self.sp_w.valueChanged.connect(lambda v: self._keep_ratio("w"))
        self.sp_h.valueChanged.connect(lambda v: self._keep_ratio("h"))
        self.chk_center.toggled.connect(self._on_field_changed)
        self.chk_ratio.toggled.connect(self._remember_ratio)
        self._ratio = 1.0

        self._load_scope(self.scope.currentIndex(), spec_override=spec)

    # ── nạp / đọc form ───────────────────────────────────────────────────────
    def _load_spec(self, spec: sl.SheetSpec):
        self._loading = True
        self.sp_rows.setValue(spec.rows)
        self.sp_cols.setValue(spec.cols)
        self.sp_w.setValue(spec.cell_w_mm)
        self.sp_h.setValue(spec.cell_h_mm)
        self.sp_gx.setValue(spec.gap_x_mm)
        self.sp_gy.setValue(spec.gap_y_mm)
        auto = spec.margin_x_mm is None and spec.margin_y_mm is None
        self.chk_center.setChecked(auto)
        mx, my = sl.resolved_margins(spec)
        self.sp_mx.setValue(max(0.0, mx))
        self.sp_my.setValue(max(0.0, my))
        self._loading = False
        self._remember_ratio()
        self.combo.set_spec(spec)
        self._base = spec
        self._update()

    def _form_values(self) -> dict:
        auto = self.chk_center.isChecked()
        return dict(rows=self.sp_rows.value(), cols=self.sp_cols.value(),
                    cell_w_mm=round(self.sp_w.value(), 1), cell_h_mm=round(self.sp_h.value(), 1),
                    gap_x_mm=round(self.sp_gx.value(), 1), gap_y_mm=round(self.sp_gy.value(), 1),
                    margin_x_mm=None if auto else round(self.sp_mx.value(), 1),
                    margin_y_mm=None if auto else round(self.sp_my.value(), 1))

    def current_spec(self) -> sl.SheetSpec:
        """Bố cục trên form: trùng preset đang chọn (và preset đó vẫn còn, cùng hình học)
        → chính preset đó (tên mới nhất), ngược lại "Tùy chỉnh"."""
        base = self._base
        cand = base.with_(**self._form_values())
        found = _matching_preset(base)
        if cand == base and found is not None:
            return found
        return cand.with_(name=CUSTOM_NAME, id="", builtin=False)

    def keyPressEvent(self, e):
        """Enter trong ô số chỉ xác nhận giá trị vừa gõ — không đóng hộp thoại (người dùng gõ
        kích thước rồi Enter rất dễ áp dụng nhầm cho cả loạt tờ). Áp dụng = bấm nút."""
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            fw = self.focusWidget()
            if isinstance(fw, QPushButton):
                fw.click()
            elif isinstance(fw, QAbstractSpinBox):
                fw.interpretText()
            e.accept()
            return
        super().keyPressEvent(e)

    # ── phạm vi ─────────────────────────────────────────────────────────────
    def _load_scope(self, i: int, spec_override=None):
        sc = self._scopes[i] if 0 <= i < len(self._scopes) else {}
        self._sample = sc.get("sample")
        only_default = sc.get("key") is None
        if only_default:
            if self.chk_default.isEnabled():          # rời phạm vi thường → nhớ lựa chọn
                self._user_default = self.chk_default.isChecked()
            self.chk_default.setChecked(True)
        elif not self.chk_default.isEnabled():        # quay lại từ "chỉ tờ tạo mới"
            self.chk_default.setChecked(self._user_default)
        self.chk_default.setEnabled(not only_default)
        spec = spec_override or sc.get("spec")
        if spec is not None and (spec_override is not None or not self._dirty):
            self._load_spec(spec)
        else:
            self._update()

    def _on_scope_changed(self, i: int):
        self._load_scope(i)

    def scope_key(self):
        sc = self._scopes[self.scope.currentIndex()] if self._scopes else {}
        return sc.get("key")

    def make_default(self) -> bool:
        return self.chk_default.isChecked()

    # ── sự kiện form ─────────────────────────────────────────────────────────
    def _on_preset_chosen(self, spec: sl.SheetSpec):
        self._dirty = True
        self._load_spec(spec)

    def _on_field_changed(self, *_):
        if self._loading:
            return
        self._dirty = True
        self.sp_mx.setEnabled(not self.chk_center.isChecked())
        self.sp_my.setEnabled(not self.chk_center.isChecked())
        self.combo.set_spec(self.current_spec())
        self._update()

    def _remember_ratio(self, *_):
        h = self.sp_h.value()
        self._ratio = self.sp_w.value() / h if h else 1.0

    def _keep_ratio(self, changed: str):
        if self._loading or not self.chk_ratio.isChecked() or self._ratio <= 0:
            return
        self._loading = True
        if changed == "w":
            self.sp_h.setValue(round(self.sp_w.value() / self._ratio, 1))
        else:
            self.sp_w.setValue(round(self.sp_h.value() * self._ratio, 1))
        self._loading = False
        self._on_field_changed()

    def _tight(self):
        self._loading = True
        self.sp_gx.setValue(0.0)
        self.sp_gy.setValue(0.0)
        self.chk_center.setChecked(True)
        self._loading = False
        self._on_field_changed()

    def _fill_page(self):
        filled = sl.fill_page(self.current_spec())
        self._loading = True
        self.sp_w.setValue(filled.cell_w_mm)
        self.sp_h.setValue(filled.cell_h_mm)
        self._loading = False
        self._remember_ratio()
        self._on_field_changed()

    def _update(self):
        spec = self.current_spec()
        self.sp_mx.setEnabled(not self.chk_center.isChecked())
        self.sp_my.setEnabled(not self.chk_center.isChecked())
        errors, warnings = sl.validate_spec(spec)
        left, top, right, bottom = sl.all_margins(spec)
        x0, y0, x1, y1 = sl.spec_windows(spec)[0].bounds()
        self.lbl_info.setText(
            f"{spec.n_slots} ảnh/tờ · mỗi ảnh {int(x1 - x0)}×{int(y1 - y0)} px "
            f"@{A4_PHOTO_DPI} DPI\n"
            f"Lề: trái {sl.fmt_mm(left)} · phải {sl.fmt_mm(right)} · trên {sl.fmt_mm(top)}"
            f" · dưới {sl.fmt_mm(bottom)} mm")
        msgs = [f"<span style='color:#ff6b6b'>✖ {e}</span>" for e in errors]
        msgs += [f"<span style='color:#f0b429'>⚠ {w}</span>" for w in warnings]
        self.lbl_msgs.setText("<br>".join(msgs))
        self.btn_ok.setEnabled(not errors)
        user = spec.id.startswith("user:")
        self.btn_rename.setEnabled(user)
        self.btn_delete.setEnabled(user)
        self.btn_save.setEnabled(not errors)
        self._timer.start()

    # ── xem trước ───────────────────────────────────────────────────────────
    def _render_preview(self):
        spec = self.current_spec()
        w, h = self.preview.width(), self.preview.height()
        pm = QPixmap(w, h)
        pm.fill(QColor("#2a2a2a"))
        note = ""
        if not sl.validate_spec(spec)[0]:
            tmp = self._preview_item(spec)
            img = render_item_scaled(tmp, (w, h), "JPG")
            p = QPainter(pm)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            if img is not None:
                p.drawImage(0, 0, img)
            scale = w / tmp.canvas_size[0]
            paint_slot_outlines(p, tmp.windows, tmp.slots, scale, labels=False)
            p.setPen(QPen(QColor("#666"), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(QRectF(0.5, 0.5, w - 1, h - 1))
            # vùng không in được của máy in thường (lề an toàn) — nét đứt mờ
            m = A4_SAFE_MARGIN_MM / A4_W_MM * w
            p.setPen(QPen(QColor(255, 107, 107, 110), 1, Qt.PenStyle.DotLine))
            p.drawRect(QRectF(m, m, w - 2 * m, h - 2 * m))
            p.end()
            lines = []
            if self._sample is not None:
                lines.append("Xem trước bằng ảnh của tờ thuộc phạm vi áp dụng.")
                over = len(overflow_slots(self._sample, spec.n_slots))
                if over:
                    lines.append(f"⚠ {over} ảnh vượt số ô mới → chuyển sang tờ khác.")
            lines.append(f"Nét chấm đỏ = lề an toàn {sl.fmt_mm(A4_SAFE_MARGIN_MM)} mm.")
            note = "\n".join(lines)
        self.preview.setPixmap(pm)
        self.lbl_preview_note.setText(note)

    def _preview_item(self, spec: sl.SheetSpec) -> PtbItem:
        """Tờ tạm: bản sao ô của tờ mẫu, đổi sang bố cục mới (không đụng tờ thật)."""
        src = self._sample
        if src is None:
            return new_a4_photo_item(spec)
        tmp = PtbItem(None, list(src.windows), len(src.slots), src.canvas_size,
                      sheet_spec=src.sheet_spec)
        for dst, s in zip(tmp.slots, src.slots):
            dst.copy_from(s)
        retarget_sheet(tmp, spec)
        return tmp

    # ── preset ──────────────────────────────────────────────────────────────
    def _write_error(self, e: Exception):
        QMessageBox.critical(
            self, "Không lưu được preset",
            f"Không ghi được file preset:\n{sl.store_path()}\n\n{e}\n\n"
            "Thư mục phần mềm có thể không cho phép ghi (vd nằm trong Program Files). "
            "Hãy chép phần mềm sang thư mục khác (vd D:\\PhotoboothComposer).")

    def _save_preset(self):
        spec = self.current_spec()
        default_name = spec.name if spec.id.startswith("user:") else spec.summary()
        name = ask_text(self, "Lưu preset", "Tên preset:", default_name)
        if not name:
            return
        sl.refresh()                    # cửa sổ app khác có thể vừa thêm / xóa preset
        try:
            existing = sl.find_by_name(name)
            if existing is not None:
                if existing.builtin:
                    QMessageBox.warning(self, "Trùng tên",
                                        "Tên này trùng preset có sẵn. Hãy chọn tên khác.")
                    return
                if ask_choice(self, "Trùng tên",
                              f"Đã có preset “{existing.name}”. Ghi đè bằng kích thước hiện tại?",
                              ["Ghi đè", "Hủy"], default=1) != 0:
                    return
                try:
                    saved = sl.update_user_spec(spec.with_(id=existing.id, name=existing.name))
                except KeyError:        # vừa bị xóa ở nơi khác → lưu thành preset mới
                    saved = sl.add_user_spec(spec, name)
            else:
                saved = sl.add_user_spec(spec, name)
        except (OSError, ValueError) as e:
            self._write_error(e)
            return
        self._base = saved
        self.combo.set_spec(saved)
        self._update()

    def _rename_preset(self):
        spec = self.current_spec()
        if not spec.id.startswith("user:"):
            return
        name = ask_text(self, "Đổi tên preset", "Tên mới:", spec.name)
        if not name or name == spec.name:
            return
        sl.refresh()
        if sl.name_taken(name, exclude_id=spec.id):
            QMessageBox.warning(self, "Trùng tên", "Đã có preset tên này. Hãy chọn tên khác.")
            return
        try:
            saved = sl.rename_user_spec(spec.id, name)
        except KeyError:
            QMessageBox.warning(self, "Preset không còn",
                                f"Preset “{spec.name}” đã bị xóa (có thể ở cửa sổ app khác).")
            self._base = spec.with_(id="", name=CUSTOM_NAME)
            self.combo.set_spec(self._base)
            self._update()
            return
        except (OSError, ValueError) as e:
            self._write_error(e)
            return
        self._base = saved
        self.combo.set_spec(saved)
        self._update()

    def _delete_preset(self):
        spec = self.current_spec()
        if not spec.id.startswith("user:"):
            return
        if ask_choice(self, "Xóa preset", f"Xóa preset “{spec.name}”?\n"
                      "Các tờ đã tạo bằng preset này không bị ảnh hưởng.",
                      ["Xóa", "Hủy"], default=1) != 0:
            return
        try:
            sl.delete_user_spec(spec.id)
        except OSError as e:
            self._write_error(e)
            return
        self._base = spec.with_(id="", name=CUSTOM_NAME)
        self.combo.set_spec(self._base)
        self._update()
