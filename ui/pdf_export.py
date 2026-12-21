"""
pdf_export.py — Xuất batch PTB ra 1 file PDF khổ A4 chất lượng cao để in màu.

Mỗi photobooth strip được đặt ở KÍCH THƯỚC VẬT LÝ cố định theo loại (giữ tỷ lệ khung,
không méo), cách đều, cùng size theo loại để cắt máy nhiều tấm cùng lúc:
  - 1×4 (và 1×3): nằm NGANG (xoay 90°), xếp 1 cột giữa, căn giữa cả ngang & dọc.
  - 2×2 / 2×3 : để đứng, lưới 2 cột.
A4 dọc, trộn nhiều loại trên trang chung (nhồi theo hàng/band, gom theo loại), chừa lề 4 mép.

Tách 2 phần: `plan_pages()` (thuần, tính bố cục — test được) và `export_pdf()` (vẽ PDF).
Tái sử dụng: models.render_item / get_layout / guess_layout, hằng số PDF_* trong constants.
"""
from collections import namedtuple

from PyQt6.QtCore import Qt, QRectF, QMarginsF
from PyQt6.QtGui import QPainter, QPdfWriter, QPageSize, QPageLayout, QTransform
from PyQt6.QtWidgets import QApplication

import models as m
from sheet_layout import mm_to_px as _mm_to_px
from constants import (
    A4_W_MM, A4_H_MM, PDF_DPI, PDF_PAGE_MARGIN_MM, PDF_GAP_MM, PDF_LAYOUT,
    PDF_1XN_PER_PAGE_DEFAULT,
)

_EPS = 0.01
_ROTATE_DEG = 90  # chiều xoay strip 1×4 khi nằm ngang (đổi nếu muốn lật hướng)

# Một strip đã được đặt chỗ: toạ độ (mm) trong vùng dùng được (đã trừ lề),
# w/h = footprint trên giấy (đã tính xoay), rotate = có xoay ảnh 90° không,
# fill = lấp đầy đúng ô (co giãn, mọi strip ĐỀU NHAU) hay contain-fit (giữ tỷ lệ).
Placement = namedtuple("Placement", "item x y w h rotate fill")


# ── phân loại + kích thước theo loại ─────────────────────────────────────────
def item_layout(item) -> str | None:
    """Loại khung của 1 PtbItem: tag tay → đoán hình học → suy theo số ô."""
    lay = m.get_layout(item.frame_path)
    if lay:
        return lay
    lay = m.guess_layout(item.windows)
    if lay:
        return lay
    return {3: "1×3", 4: "2×2", 6: "2×3"}.get(len(item.windows))


def _strip_aspect(item) -> float:
    """Tỷ lệ cao/rộng thật của khung (fallback khi loại lạ)."""
    frame = m.cached_frame(item.frame_path)
    if frame is None or frame.width() == 0:
        return 3.0
    return frame.height() / frame.width()


def _mode(item) -> str:
    """'stack' (1×N xoay ngang, 6/trang) hay 'grid' (2×N đứng, cố định)."""
    cfg = PDF_LAYOUT.get(item_layout(item))
    if cfg:
        return cfg["mode"]
    lay = item_layout(item) or ""
    return "grid" if lay.startswith("2") else "stack"


def _stack_strip_mm(item):
    """(rộng_mm, cao_mm) của strip ĐỨNG 1×N (trước khi xoay)."""
    cfg = PDF_LAYOUT.get(item_layout(item))
    if cfg and "strip_mm" in cfg:
        return cfg["strip_mm"]
    w = 50.0
    return w, w * _strip_aspect(item)


def _grid_cell(item):
    """(rộng_mm, cao_mm) cho strip 2 cột (mode grid)."""
    cfg = PDF_LAYOUT.get(item_layout(item))
    if cfg and "cell_mm" in cfg:
        return cfg["cell_mm"]
    w = 95.0
    return w, w * _strip_aspect(item)


def _group_by_layout(items):
    """Gom theo loại (giữ thứ tự batch trong loại; loại theo thứ tự xuất hiện)."""
    order, buckets = [], {}
    for it in items:
        key = item_layout(it) or "?"
        if key not in buckets:
            buckets[key] = []
            order.append(key)
        buckets[key].append(it)
    return order, buckets


# ── thuật toán xếp trang (thuần) ─────────────────────────────────────────────
def plan_pages(items, per_page_1xn=PDF_1XN_PER_PAGE_DEFAULT):
    """Xếp strip thành các trang A4 dọc. Trả list[ list[Placement] ].

    - 1×N (stack): XOAY NGANG, xếp chồng sát nhau. `per_page_1xn`:
        * 6 → auto-fit (co nhỏ) để vừa 6 strip/trang (~4.75×14.25cm).
        * 5 → dùng kích thước thật (đúng 5×15cm), 5 strip/trang.
      Ô cố định fill từ ô trên cùng; cả khối căn giữa dọc.
    - 2×N (grid) : ĐỨNG, kích thước cố định, shelf-pack (trộn loại) + căn giữa ngang/dọc.
    Trang 1×N đứng trước, rồi tới trang 2×N."""
    if not items:
        return []
    stack_items = [it for it in items if _mode(it) == "stack"]
    grid_items = [it for it in items if _mode(it) == "grid"]
    return _plan_stack(stack_items, per_page_1xn) + _plan_grid(grid_items)


def _plan_stack(items, per_page):
    """1×N xoay ngang, xếp chồng sát nhau; ô cố định, fill từ ô trên cùng, khối căn giữa dọc.

    per_page=6 → auto-fit co nhỏ để vừa 6; per_page=5 → kích thước thật (đúng 5×15cm)."""
    if not items:
        return []
    usable_w = A4_W_MM - 2 * PDF_PAGE_MARGIN_MM
    usable_h = A4_H_MM - 2 * PDF_PAGE_MARGIN_MM
    pages = []
    order, buckets = _group_by_layout(items)
    for key in order:
        group = buckets[key]
        sw, sh = _stack_strip_mm(group[0])           # strip đứng (rộng, cao)
        asp = sh / sw
        if per_page == 6:                            # auto-fit cho đủ 6 (sát nhau, gap 0)
            cap = 6
            fp_h = usable_h / cap                     # cao footprint = bề rộng strip
            fp_w = min(fp_h * asp, usable_w)          # rộng footprint = chiều cao strip
        else:                                         # kích thước thật → fits 5
            fp_h = min(sw, usable_h)
            fp_w = min(sh, usable_w)
            cap = max(1, int((usable_h + _EPS) // fp_h))
        x = (usable_w - fp_w) / 2.0                   # căn giữa ngang
        top0 = (usable_h - cap * fp_h) / 2.0          # căn giữa dọc cả khối cap ô
        for i in range(0, len(group), cap):
            page = []
            for j, it in enumerate(group[i:i + cap]):
                # fill=True → 1×4 lấp đầy đúng ô → mọi strip bằng nhau (co giãn nhẹ nếu lệch tỷ lệ)
                page.append(Placement(it, x, top0 + j * fp_h, fp_w, fp_h, True, True))
            pages.append(page)
    return pages


def _plan_grid(items):
    """2×N đứng, kích thước cố định, shelf-pack (trộn loại) + căn giữa ngang/dọc."""
    if not items:
        return []
    usable_w = A4_W_MM - 2 * PDF_PAGE_MARGIN_MM
    usable_h = A4_H_MM - 2 * PDF_PAGE_MARGIN_MM
    gap = PDF_GAP_MM
    order, buckets = _group_by_layout(items)
    ordered = [it for k in order for it in buckets[k]]

    pages, page = [], []
    x = y = row_h = 0.0
    for it in ordered:
        fp_w, fp_h = _grid_cell(it)
        fp_w = min(fp_w, usable_w)
        fp_h = min(fp_h, usable_h)
        if x > 0 and x + fp_w > usable_w + _EPS:      # hết hàng
            x = 0.0
            y += row_h + gap
            row_h = 0.0
        if y + fp_h > usable_h + _EPS:                # hết trang
            if page:
                pages.append(page)
            page = []
            x = y = row_h = 0.0
        page.append(Placement(it, x, y, fp_w, fp_h, False, False))  # grid: giữ tỷ lệ (contain-fit)
        x += fp_w + gap
        row_h = max(row_h, fp_h)
    if page:
        pages.append(page)

    for pg in pages:
        _center_grid_page(pg, usable_w, usable_h)
    return pages


def _center_grid_page(pg, usable_w, usable_h):
    """Căn giữa ngang từng hàng + căn giữa dọc cả trang (in-place)."""
    rows = {}
    for p in pg:
        rows.setdefault(round(p.y, 3), []).append(p)
    used_h = max(p.y + p.h for p in pg)
    dy = (usable_h - used_h) / 2.0
    out = []
    for row in rows.values():
        row_w = max(p.x + p.w for p in row)
        dx = (usable_w - row_w) / 2.0
        for p in row:
            out.append(p._replace(x=p.x + dx, y=p.y + dy))
    pg[:] = out


# ── render PDF ───────────────────────────────────────────────────────────────
def _draw_placement(painter, p, dpi):
    img = m.render_item(p.item, "JPG")     # nền trắng cho in
    if img is None:
        return
    if p.rotate:
        img = img.transformed(QTransform().rotate(_ROTATE_DEG),
                              Qt.TransformationMode.SmoothTransformation)
    M = PDF_PAGE_MARGIN_MM
    bx = _mm_to_px(M + p.x, dpi)
    by = _mm_to_px(M + p.y, dpi)
    bw = _mm_to_px(p.w, dpi)
    bh = _mm_to_px(p.h, dpi)
    iw, ih = img.width(), img.height()
    if iw == 0 or ih == 0:
        return
    if p.fill:
        # lấp đầy đúng ô → mọi strip cùng kích thước (co giãn nếu lệch tỷ lệ)
        dest = QRectF(bx, by, bw, bh)
    else:
        # contain-fit giữ tỷ lệ, canh giữa footprint
        s = min(bw / iw, bh / ih)
        dw, dh = iw * s, ih * s
        dest = QRectF(bx + (bw - dw) / 2.0, by + (bh - dh) / 2.0, dw, dh)
    painter.drawImage(dest, img)


def open_a4_pdf(path: str, dpi: float = PDF_DPI):
    """QPdfWriter A4 dọc, lề 0 (tự quản lý lề trong toạ độ), toạ độ = px ở `dpi`.
    Trả (writer, painter) — nhớ painter.end(). Dùng chung cho BatchMode + A4PhotoMode."""
    writer = QPdfWriter(path)
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageOrientation(QPageLayout.Orientation.Portrait)
    writer.setResolution(int(dpi))
    writer.setPageMargins(QMarginsF(0, 0, 0, 0))
    painter = QPainter(writer)
    painter.setRenderHints(
        QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
    )
    return writer, painter


def export_pdf(items, path, dpi=PDF_DPI, per_page_1xn=PDF_1XN_PER_PAGE_DEFAULT, progress=None):
    """Xuất tất cả items ra 1 file PDF A4. Trả (n_pages, n_strips_drawn).
    per_page_1xn: số strip 1×N mỗi trang (6 = auto-fit; 5 = đúng 5×15cm)."""
    pages = plan_pages(items, per_page_1xn)
    if not pages:
        return 0, 0

    writer, painter = open_a4_pdf(path, dpi)
    total = sum(len(p) for p in pages)
    drawn = 0
    try:
        for pi, page in enumerate(pages):
            for j, p in enumerate(page):
                if progress is not None:
                    if progress.wasCanceled():
                        # chỉ tính trang đã có nội dung (newPage gọi ngay trước khi vẽ)
                        return pi + (1 if j > 0 else 0), drawn
                    progress.setValue(drawn)
                    QApplication.processEvents()
                if j == 0 and pi > 0:
                    writer.newPage()
                _draw_placement(painter, p, dpi)
                drawn += 1
    finally:
        painter.end()
    return len(pages), total
