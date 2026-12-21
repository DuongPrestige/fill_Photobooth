"""
sheet_layout.py — Bố cục tờ A4 cho chế độ "Ghép ảnh bo góc" (logic thuần, KHÔNG UI).

`SheetSpec` mô tả một lưới ảnh trên tờ A4 dọc, đơn vị mm: số hàng × cột, kích thước
mỗi ảnh, khe giữa ảnh và lề (để trống = tự căn giữa). Mỗi tờ (`PtbItem.sheet_spec`) giữ
một BẢN SAO bố cục của riêng nó → sửa/xóa preset không làm đổi tờ đã tạo.

Public API:
    SheetSpec, DEFAULT_SPEC, BUILTIN_SPECS
    mm_to_px(mm, dpi) / page_size_px(dpi)
    resolved_margins(spec) / content_size_mm(spec) / spec_rects_mm(spec)
    spec_windows(spec, dpi)       -> list[RectShape] (px, làm tròn theo TỪNG MÉP ô)
    spec_signature(spec)          -> tuple px (so sánh / nhóm tờ cùng bố cục)
    validate_spec(spec)           -> (errors, warnings)  (tiếng Việt)
    fill_page(spec)               -> SheetSpec có ô lớn nhất vừa tờ
    Kho preset người dùng (a4_presets.json, chỉ trên máy này):
    all_specs(), user_specs(), find_spec(id), add_user_spec(spec, name),
    update_user_spec(spec), rename_user_spec(id, name), delete_user_spec(id),
    find_by_name(name), name_taken(name, exclude_id), last_used_spec(), set_last_used(spec),
    take_load_error(), store_path(), refresh() (đọc lại file ở lần sau)

Import: constants, shapes, frame_utils (JSON helper). KHÔNG import models / ui.
"""
import time
from dataclasses import dataclass, replace

import frame_utils as fu
import shapes as sh
from constants import (
    A4_W_MM, A4_H_MM, A4_PHOTO_DPI, A4_PHOTO_W_MM, A4_PHOTO_H_MM,
    A4_PHOTO_GAP_X_MM, A4_PHOTO_GAP_Y_MM, A4_PHOTO_MARGIN_X_MM, A4_PHOTO_MARGIN_Y_MM,
    A4_PHOTO_ROWS, A4_PHOTO_COLS, A4_SAFE_MARGIN_MM, A4_PRESETS_FILE,
)

MIN_CELL_MM = 10.0          # ảnh nhỏ hơn → khó cắt, chặn
MAX_GRID = 12               # tối đa số hàng / số cột
MAX_SLOTS = 60              # tối đa số ảnh trên 1 tờ
WARN_GAP_MM = 2.0           # khe 0 < g < 2 mm → khó cắt
EPS_MM = 0.05               # dung sai so sánh mm (làm tròn 1 chữ số)
STORE_VERSION = 1


def fmt_mm(v: float) -> str:
    """58.6 → '58.6', 70.0 → '70'."""
    s = f"{v:.1f}"
    return s[:-2] if s.endswith(".0") else s


@dataclass(frozen=True)
class SheetSpec:
    name: str
    rows: int = A4_PHOTO_ROWS
    cols: int = A4_PHOTO_COLS
    cell_w_mm: float = A4_PHOTO_W_MM
    cell_h_mm: float = A4_PHOTO_H_MM
    gap_x_mm: float = 0.0
    gap_y_mm: float = 0.0
    margin_x_mm: float | None = None      # lề trái; None = tự căn giữa ngang
    margin_y_mm: float | None = None      # lề trên; None = tự căn giữa dọc
    id: str = ""                          # "builtin:…" / "user:…" / "" (chưa lưu)
    builtin: bool = False

    @property
    def n_slots(self) -> int:
        return self.rows * self.cols

    def grid_label(self) -> str:
        return "1 ảnh" if self.n_slots == 1 else f"{self.rows}×{self.cols}"

    def size_label(self) -> str:
        return f"{fmt_mm(self.cell_w_mm)}×{fmt_mm(self.cell_h_mm)} mm"

    def summary(self) -> str:
        return f"{self.grid_label()} · {self.size_label()}"

    def spacing_label(self) -> str:
        """Khe + lề, vd 'khe 4.8/5.3 · lề 12.3/10.3 mm' — phân biệt 2 bố cục cùng summary()."""
        parts = []
        if self.n_slots > 1:
            parts.append("sát nhau" if not (self.gap_x_mm or self.gap_y_mm)
                         else f"khe {fmt_mm(self.gap_x_mm)}/{fmt_mm(self.gap_y_mm)}")
        if self.margin_x_mm is None and self.margin_y_mm is None:
            parts.append("căn giữa")
        else:
            mx = "giữa" if self.margin_x_mm is None else fmt_mm(self.margin_x_mm)
            my = "giữa" if self.margin_y_mm is None else fmt_mm(self.margin_y_mm)
            parts.append(f"lề {mx}/{my} mm")
        return " · ".join(parts)

    def slug(self) -> str:
        """Tên ngắn cho file xuất, vd 'a4_3x3' / 'a4_1anh'."""
        return "a4_1anh" if self.n_slots == 1 else f"a4_{self.rows}x{self.cols}"

    def with_(self, **kw) -> "SheetSpec":
        return replace(self, **kw)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "name": self.name, "rows": self.rows, "cols": self.cols,
            "cell_w_mm": self.cell_w_mm, "cell_h_mm": self.cell_h_mm,
            "gap_x_mm": self.gap_x_mm, "gap_y_mm": self.gap_y_mm,
            "margin_x_mm": self.margin_x_mm, "margin_y_mm": self.margin_y_mm,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "SheetSpec":
        def num(key, default, lo=0.0, hi=1000.0):
            try:
                return max(lo, min(hi, round(float(d.get(key, default)), 1)))
            except (TypeError, ValueError):
                return default

        def opt(key):
            v = d.get(key)
            if v is None:
                return None
            try:
                return max(0.0, min(A4_H_MM, round(float(v), 1)))
            except (TypeError, ValueError):
                return None

        def cnt(key, default):
            try:
                return max(1, min(MAX_GRID, int(d.get(key, default))))
            except (TypeError, ValueError):
                return default

        return cls(
            name=str(d.get("name") or "Bố cục"),
            rows=cnt("rows", A4_PHOTO_ROWS), cols=cnt("cols", A4_PHOTO_COLS),
            cell_w_mm=num("cell_w_mm", A4_PHOTO_W_MM, 1.0, A4_W_MM),
            cell_h_mm=num("cell_h_mm", A4_PHOTO_H_MM, 1.0, A4_H_MM),
            gap_x_mm=num("gap_x_mm", 0.0, 0.0, A4_W_MM),
            gap_y_mm=num("gap_y_mm", 0.0, 0.0, A4_H_MM),
            margin_x_mm=opt("margin_x_mm"), margin_y_mm=opt("margin_y_mm"),
            id=str(d.get("id") or ""), builtin=False,
        )


DEFAULT_SPEC = SheetSpec(
    "3×3 chuẩn", A4_PHOTO_ROWS, A4_PHOTO_COLS, A4_PHOTO_W_MM, A4_PHOTO_H_MM,
    A4_PHOTO_GAP_X_MM, A4_PHOTO_GAP_Y_MM, A4_PHOTO_MARGIN_X_MM, A4_PHOTO_MARGIN_Y_MM,
    id="builtin:3x3", builtin=True,
)
_FULL = 2 * A4_SAFE_MARGIN_MM
BUILTIN_SPECS: tuple[SheetSpec, ...] = (
    DEFAULT_SPEC,
    SheetSpec("3×3 sát nhau", 3, 3, A4_PHOTO_W_MM, A4_PHOTO_H_MM, 0.0, 0.0, None, None,
              id="builtin:3x3-tight", builtin=True),
    SheetSpec(f"1 ảnh full A4 (lề {fmt_mm(A4_SAFE_MARGIN_MM)} mm)", 1, 1,
              round(A4_W_MM - _FULL, 1), round(A4_H_MM - _FULL, 1), 0.0, 0.0, None, None,
              id="builtin:full-safe", builtin=True),
    SheetSpec("1 ảnh tràn lề (210×297)", 1, 1, A4_W_MM, A4_H_MM, 0.0, 0.0, 0.0, 0.0,
              id="builtin:full-bleed", builtin=True),
)


# ── hình học ────────────────────────────────────────────────────────────────
def mm_to_px(mm: float, dpi: float = A4_PHOTO_DPI) -> float:
    return mm / 25.4 * dpi


def _px(mm: float, dpi: float) -> int:
    return int(round(mm_to_px(mm, dpi)))


def page_size_px(dpi: float = A4_PHOTO_DPI) -> tuple[int, int]:
    return _px(A4_W_MM, dpi), _px(A4_H_MM, dpi)


def content_size_mm(spec: SheetSpec) -> tuple[float, float]:
    """Kích thước khối lưới ảnh (không tính lề)."""
    w = spec.cols * spec.cell_w_mm + (spec.cols - 1) * spec.gap_x_mm
    h = spec.rows * spec.cell_h_mm + (spec.rows - 1) * spec.gap_y_mm
    return w, h


def resolved_margins(spec: SheetSpec) -> tuple[float, float]:
    """(lề trái, lề trên) mm — tự căn giữa khi lề để trống."""
    cw, ch = content_size_mm(spec)
    mx = spec.margin_x_mm if spec.margin_x_mm is not None else (A4_W_MM - cw) / 2.0
    my = spec.margin_y_mm if spec.margin_y_mm is not None else (A4_H_MM - ch) / 2.0
    return mx, my


def all_margins(spec: SheetSpec) -> tuple[float, float, float, float]:
    """(trái, trên, phải, dưới) mm."""
    cw, ch = content_size_mm(spec)
    mx, my = resolved_margins(spec)
    return mx, my, A4_W_MM - mx - cw, A4_H_MM - my - ch


def spec_rects_mm(spec: SheetSpec) -> list[tuple[float, float, float, float]]:
    """Ô ảnh (x0, y0, x1, y1) mm, thứ tự hàng trước (trái→phải, trên→dưới)."""
    mx, my = resolved_margins(spec)
    out = []
    for r in range(spec.rows):
        y0 = my + r * (spec.cell_h_mm + spec.gap_y_mm)
        for c in range(spec.cols):
            x0 = mx + c * (spec.cell_w_mm + spec.gap_x_mm)
            out.append((x0, y0, x0 + spec.cell_w_mm, y0 + spec.cell_h_mm))
    return out


def _px_rects(spec: SheetSpec, dpi: float) -> list[tuple[int, int, int, int]]:
    # Làm tròn TỪNG MÉP từ toạ độ mm (không cộng dồn giá trị đã làm tròn) → ô sát nhau
    # dùng chung đúng 1 mép, không hở vệt trắng 1 px; 3×3 chuẩn ra đúng pixel như bản cũ.
    return [(_px(x0, dpi), _px(y0, dpi), _px(x1, dpi), _px(y1, dpi))
            for x0, y0, x1, y1 in spec_rects_mm(spec)]


def spec_windows(spec: SheetSpec, dpi: float = A4_PHOTO_DPI) -> list:
    """Ô ảnh dạng RectShape (px). Mỗi lần gọi tạo object MỚI (shape là mutable)."""
    return [sh.RectShape(*r) for r in _px_rects(spec, dpi)]


def spec_signature(spec: SheetSpec, dpi: float = A4_PHOTO_DPI) -> tuple:
    """Định danh hình học (px) — hai bố cục cùng signature thì in ra giống hệt nhau."""
    return tuple(_px_rects(spec, dpi))


def same_geometry(a: SheetSpec | None, b: SheetSpec | None) -> bool:
    if a is None or b is None:
        return a is b
    return spec_signature(a) == spec_signature(b)


def validate_spec(spec: SheetSpec) -> tuple[list[str], list[str]]:
    """(lỗi — chặn áp dụng, cảnh báo — vẫn cho áp dụng). Tiếng Việt."""
    errors, warnings = [], []
    if not (1 <= spec.rows <= MAX_GRID and 1 <= spec.cols <= MAX_GRID):
        errors.append(f"Số hàng / cột phải từ 1 đến {MAX_GRID}.")
    if spec.n_slots > MAX_SLOTS:
        errors.append(f"Tối đa {MAX_SLOTS} ảnh mỗi tờ (đang là {spec.n_slots}).")
    if spec.cell_w_mm < MIN_CELL_MM - EPS_MM or spec.cell_h_mm < MIN_CELL_MM - EPS_MM:
        errors.append(f"Ảnh phải rộng/cao ít nhất {fmt_mm(MIN_CELL_MM)} mm.")
    if spec.gap_x_mm < 0 or spec.gap_y_mm < 0:
        errors.append("Khe giữa ảnh không được âm.")
    for m in (spec.margin_x_mm, spec.margin_y_mm):
        if m is not None and m < 0:
            errors.append("Lề không được âm.")
            break
    cw, ch = content_size_mm(spec)
    left, top, right, bottom = all_margins(spec)
    if cw > A4_W_MM + EPS_MM or right < -EPS_MM:
        errors.append(f"Lưới ảnh rộng {fmt_mm(cw)} mm + lề vượt khổ A4 ({fmt_mm(A4_W_MM)} mm).")
    if ch > A4_H_MM + EPS_MM or bottom < -EPS_MM:
        errors.append(f"Lưới ảnh cao {fmt_mm(ch)} mm + lề vượt khổ A4 ({fmt_mm(A4_H_MM)} mm).")
    if errors:
        return errors, warnings

    min_m = min(left, top, right, bottom)
    if min_m < EPS_MM:
        warnings.append("Ảnh sát mép giấy (lề 0 mm): hầu hết máy in KHÔNG in tràn lề, "
                        "mép ảnh sẽ bị xén 3–6 mm.")
    elif min_m < A4_SAFE_MARGIN_MM - EPS_MM:
        warnings.append(f"Lề nhỏ nhất {fmt_mm(min_m)} mm < {fmt_mm(A4_SAFE_MARGIN_MM)} mm: "
                        "máy in thường không in sát mép, ảnh có thể bị xén.")
    gaps = [g for g, n in ((spec.gap_x_mm, spec.cols), (spec.gap_y_mm, spec.rows)) if n > 1]
    if any(g < EPS_MM for g in gaps):
        warnings.append("Khe 0 mm (sát nhau): các ảnh dùng chung đường cắt — cắt lệch sẽ "
                        "dính một chút viền ảnh bên cạnh.")
    elif any(g < WARN_GAP_MM - EPS_MM for g in gaps):
        warnings.append(f"Khe dưới {fmt_mm(WARN_GAP_MM)} mm khó cắt chính xác.")
    return errors, warnings


def fill_page(spec: SheetSpec) -> SheetSpec:
    """Ô lớn nhất vừa tờ với số hàng/cột + khe hiện tại. Lề tự căn giữa → chừa lề an
    toàn khi in; lề nhập tay → chừa lề đó ở cả hai phía. Làm tròn xuống 0.1 mm."""
    mx = A4_SAFE_MARGIN_MM if spec.margin_x_mm is None else spec.margin_x_mm
    my = A4_SAFE_MARGIN_MM if spec.margin_y_mm is None else spec.margin_y_mm
    w = (A4_W_MM - 2 * mx - (spec.cols - 1) * spec.gap_x_mm) / spec.cols
    h = (A4_H_MM - 2 * my - (spec.rows - 1) * spec.gap_y_mm) / spec.rows
    w = max(MIN_CELL_MM, int(w * 10 + 1e-6) / 10.0)
    h = max(MIN_CELL_MM, int(h * 10 + 1e-6) / 10.0)
    return spec.with_(cell_w_mm=w, cell_h_mm=h)


# ── kho preset người dùng ───────────────────────────────────────────────────
# Mỗi lần ghi đều ĐỌC LẠI file rồi mới sửa (2 cửa sổ app mở cùng lúc không xóa preset của
# nhau). File đang bị khóa / không đọc được → KHÔNG ghi đè (dữ liệu trong đó có thể vẫn tốt).
_store_path = A4_PRESETS_FILE
_store: dict | None = None          # bản đọc gần nhất (None = chưa đọc được)
_load_error: str | None = None
_load_unreadable = False             # _load_error là lỗi "file bị khóa" (tự hết khi đọc lại được)
MAX_NAME = 60


def set_store_path(path: str):
    """Đổi file preset (dùng cho kiểm thử)."""
    global _store_path, _store, _load_error
    _store_path, _store, _load_error = path, None, None


def store_path() -> str:
    """File preset đang dùng (để báo lỗi cho người dùng)."""
    return _store_path


def _normalize(raw) -> dict:
    if not isinstance(raw, dict):
        raw = {}
    presets = raw.get("presets") if isinstance(raw.get("presets"), list) else []
    return {
        "version": STORE_VERSION,
        "last_used": raw.get("last_used") if isinstance(raw.get("last_used"), dict) else None,
        "presets": [p for p in presets
                    if isinstance(p, dict) and str(p.get("id", "")).startswith("user:")],
    }


def _read() -> dict | None:
    """Đọc file preset. None = file có nhưng đang không mở được (không được ghi đè)."""
    global _load_error, _load_unreadable
    try:
        data = _normalize(fu.read_json(_store_path, None, backup_corrupt=True))
    except fu.JsonCorrupt as e:
        _load_error, _load_unreadable = str(e), False
        return _normalize(None)
    except fu.JsonUnreadable as e:
        _load_error, _load_unreadable = str(e), True
        return None
    if _load_unreadable:                 # lần trước bị khóa, giờ đọc được → không báo nữa
        _load_error, _load_unreadable = None, False
    return data


def refresh():
    """Bỏ bản cache → lần đọc sau đọc lại file (preset có thể vừa đổi ở cửa sổ app khác)."""
    global _store
    _store = None


def _data() -> dict:
    """Dữ liệu để đọc (có cache). Chưa đọc được file → danh sách trống tạm thời, lần sau thử lại."""
    global _store
    if _store is None:
        _store = _read()
    return _store if _store is not None else _normalize(None)


def _mutate(fn):
    """Đọc lại file, áp `fn(data)`, ghi lại. Ném OSError nếu không đọc/ghi được (file cũ
    giữ nguyên). Trả giá trị của fn."""
    global _store
    fresh = _read()
    if fresh is None:
        raise OSError(f"File preset đang bị chương trình khác giữ hoặc không đọc được:\n"
                      f"{_store_path}\nHãy thử lại sau giây lát.")
    result = fn(fresh)
    fu.write_json_atomic(_store_path, fresh)
    _store = fresh
    return result


def take_load_error() -> str | None:
    """Thông báo lỗi đọc file preset (chỉ trả 1 lần) để UI báo cho người dùng."""
    global _load_error
    _data()
    err, _load_error = _load_error, None
    return err


def user_specs() -> list[SheetSpec]:
    return [SheetSpec.from_dict(p) for p in _data()["presets"]]


def all_specs() -> list[SheetSpec]:
    return list(BUILTIN_SPECS) + user_specs()


def find_spec(spec_id: str) -> SheetSpec | None:
    if not spec_id:
        return None
    return next((s for s in all_specs() if s.id == spec_id), None)


def find_by_name(name: str, exclude_id: str = "") -> SheetSpec | None:
    """Preset (có sẵn hoặc người dùng) trùng tên, không phân biệt hoa thường. So theo đúng tên
    SẼ được lưu (cắt MAX_NAME ký tự) → 2 tên dài khác đuôi không thành 2 preset trùng tên."""
    key = _name_key(name)
    return next((s for s in all_specs()
                 if _name_key(s.name) == key and s.id != exclude_id), None)


def name_taken(name: str, exclude_id: str = "") -> bool:
    return find_by_name(name, exclude_id) is not None


def _name_key(name: str) -> str:
    return (name or "").strip()[:MAX_NAME].strip().casefold()


def _clean_name(name: str) -> str:
    name = (name or "").strip()[:MAX_NAME].strip()
    if not name:
        raise ValueError("Tên preset không được để trống.")
    return name


def _find_entry(data: dict, spec_id: str) -> dict:
    for p in data["presets"]:
        if p.get("id") == spec_id:
            return p
    raise KeyError(spec_id)


def add_user_spec(spec: SheetSpec, name: str) -> SheetSpec:
    """Lưu bố cục thành preset mới. Ném ValueError (tên) / OSError (không đọc/ghi được file)."""
    new = spec.with_(name=_clean_name(name), id=f"user:{int(time.time() * 1000)}",
                     builtin=False)

    def fn(data):
        nonlocal new
        ids = {p.get("id") for p in data["presets"]}
        while new.id in ids:                        # bấm lưu 2 lần trong cùng 1 ms
            new = new.with_(id=new.id + "_")
        data["presets"].append(new.to_dict())
    _mutate(fn)
    return new


def update_user_spec(spec: SheetSpec) -> SheetSpec:
    """Ghi đè preset người dùng cùng id (giữ tên đang lưu). Ném KeyError / OSError."""
    def fn(data):
        entry = _find_entry(data, spec.id)
        new = spec.with_(name=str(entry.get("name") or spec.name), builtin=False).to_dict()
        entry.clear()
        entry.update(new)
    _mutate(fn)
    return find_spec(spec.id)


def rename_user_spec(spec_id: str, name: str) -> SheetSpec:
    name = _clean_name(name)
    _mutate(lambda data: _find_entry(data, spec_id).__setitem__("name", name))
    return find_spec(spec_id)


def delete_user_spec(spec_id: str):
    def fn(data):
        data["presets"] = [p for p in data["presets"] if p.get("id") != spec_id]
    _mutate(fn)


def last_used_spec() -> SheetSpec:
    """Bố cục dùng lần trước (preset còn tồn tại → lấy bản mới nhất của preset)."""
    d = _data().get("last_used")
    if not d:
        return DEFAULT_SPEC
    found = find_spec(str(d.get("id", "")))
    return found if found is not None else SheetSpec.from_dict(d)


def set_last_used(spec: SheetSpec):
    """Nhớ bố cục mặc định cho tờ mới. Lỗi đọc/ghi file bị bỏ qua (không quan trọng)."""
    try:
        _mutate(lambda data: data.__setitem__("last_used", spec.to_dict()))
    except OSError:
        pass
