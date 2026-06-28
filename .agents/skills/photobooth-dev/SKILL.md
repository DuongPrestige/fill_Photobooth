---
name: photobooth-dev
description: Development guide for the Fill Photobooth PyQt6 desktop application. Use when adding new features, modifying UI modes, extending image processing, or debugging this codebase. Covers architecture decisions, file placement, and PyQt6 patterns specific to this project.
---

# Fill Photobooth — Development Skill

## When to Use This Skill

Use when working on any task in this repository:
- Thêm chức năng mới (new mode, new widget, new export option)
- Sửa logic xử lý ảnh (detect window, compositing, zoom/pan)
- Debug UI bugs hoặc visual regression
- Refactor hoặc tổ chức lại code
- Hiểu luồng dữ liệu từ frame PNG → output image

## Architecture at a Glance

```
frame_utils.py   ← pure image logic (no Qt widgets, no local imports)
shapes.py        ← pure shape logic for fill regions (no local imports)
constants.py     ← all constants + BASE paths
models.py        ← Slot, PtbItem, caches, meta store  (imports: constants, frame_utils, shapes)
ui/              ← all GUI
  helpers.py     ← btn_style, photo_thumb, line_edit_style, make_checkerboard
  frame_gallery  ← FrameThumb, FrameGallery (has reload())
  strip_canvas   ← StripCanvas (interactive, shape-aware)
  region_edit    ← RegionEditMixin (shared region-edit state machine; no models import)
  strip_canvas   ← StripCanvas (compose; mixes RegionEditMixin for in-canvas region editing)
  strip_editor   ← StripEditor (reused by SingleMode + BatchMode; "Sửa ảnh/Sửa vùng" toggle)
  single_mode.py ← SingleMode (single PTB workflow; + delete-frame)
  batch_mode.py  ← BatchMode (batch PTB workflow; + delete-PTB)
  frame_manager.py ← FrameManager + RegionEditorCanvas (frame CRUD + manual region editing)
  main_window.py ← MainWindow + mode switch (3 modes)
main.py          ← entry point
```

**Golden rule:** `frame_utils.py`, `shapes.py`, and `constants.py` must never import from local project modules.

## Key Data Flow

```
1. User picks frame PNG
   → models.resolve_regions(path) → list[Shape]
       • manual override in frames_meta.json if present (FrameManager edits)
       • else frame_utils.detect_windows(path) wrapped as RectShape
   → PtbItem(frame_path, windows, n_slots) created
   ⚠ UI calls resolve_regions, NOT detect_windows directly.

2. User loads photos
   → slot.path set for each Slot

3. Canvas renders preview
   → frame_utils.compose_strip(frame_img, windows, slot_dicts)
       • cover-fit/zoom/pan use shape.bounds()
       • clipping uses shape.clip_path() (setClipPath)
   → QPixmap drawn on StripCanvas

4. User exports
   → models.render_item(item, fmt) → QImage → saved to disk
```

## Fill Regions & Shapes

- A fill region is a `Shape` (`shapes.py`): `RectShape`, `EllipseShape`, `StarShape`,
  `PolygonShape`. Interface: `bounds()`, `contains(x,y)`, `clip_path()`, `to_dict()`,
  plus editor helpers `translate()`, `handles()`, `move_handle()`, `from_bbox()`.
- `shapes.shape_from_any(obj)` coerces legacy rect tuples `[x0,y0,x1,y1]` (old cache)
  OR shape dicts into `Shape` — this is the backward-compat linchpin.
- **Two persistence files, kept separate on purpose:**
  - `frames_cache.json` — auto-detection cache (safe to delete to force re-detect).
  - `frames_meta.json` — user data: `display_name` + manual `regions`. NEVER delete
    this to "reset detection"; deleting it discards the user's manual edits.
- Manual regions **override** auto-detection via `models.resolve_regions`.

## Region editing lives in a shared mixin

- `ui/region_edit.py :: RegionEditMixin` owns the add/move/resize/delete state machine
  (modes idle/creating/creating_poly/moving/resizing), hit-testing, overlay drawing,
  and `_SHAPE_ITEMS`/`_cls_for`. It imports only `shapes` + PyQt6 — never `models`.
- Both `RegionEditorCanvas` (FrameManager) and `StripCanvas` mix it in. They differ via hooks:
  `_regions()`, `_region_frame_size()`, `_region_selected()`, `_set_region_selected()`,
  `_on_region_added()`, `_on_region_removed()`, `_on_region_mutated()`.
- **RegionEditorCanvas**: regions are a flat `self.shapes`; `_on_region_mutated` only signals
  (FrameManager saves explicitly via its button).
- **StripCanvas**: regions are `self.item.windows` and MUST stay parallel with `self.item.slots`
  and `self._slot_imgs`. Adding/removing a region must add/remove the matching slot (do it in
  the hooks, never mutate the list directly). `_on_region_mutated` auto-saves via
  `set_manual_regions` and re-runs `clamp_slot`. A `set_region_mode(bool)` toggle (driven by the
  StripEditor toggle) decides whether mouse drags edit photos or regions.
- `models.delete_frame(path)` = os.remove + delete_frame_meta + forget_cache; used by both
  FrameManager and SingleMode. SingleMode/FrameManager emit `framesChanged`; MainWindow fans that
  out to reload all three galleries.
- `BatchMode._generate` deep-copies shapes per PtbItem (`shape_from_any(s.to_dict())`) so editing
  one PTB's regions never affects siblings that cycle the same frame.

## Zoom/Pan Rules (Critical Invariant)

- `slot.zoom` is a **multiplier on the cover scale**, not absolute scale
  - `zoom = 1.0` → photo exactly fills window (minimum; no empty space)
  - `zoom = 4.0` → maximum zoom in
- After ANY change to `slot.zoom`, `slot.dx`, or `slot.dy`:
  → call `canvas.clamp_slot(idx)` to enforce bounds
  → call `canvas._render()` to refresh display

## Adding a New Feature — Decision Tree

```
Is it fill-region shape geometry (math/clip/hit-test)?
  YES → add to shapes.py (pure, no local imports)
  NO  →
Is it image processing logic?
  YES → add to frame_utils.py (pure function, no Qt widgets)
  NO  →
    Is it shared data/state or persistence?
      YES → add to models.py
      NO  →
        Is it a reusable widget?
          YES → new file in ui/ (e.g. ui/my_widget.py)
          NO  → add to the relevant mode file (ui/single_mode.py / batch_mode.py / frame_manager.py)
```

## Adding a New Mode (e.g. a print mode)

Files are named by function (single_mode / batch_mode / frame_manager), not letters.
1. Create `ui/print_mode.py` (class `PrintMode`) following the pattern of `ui/single_mode.py`
2. In `ui/main_window.py`:
   - Import `PrintMode`
   - Append a `QPushButton` to the `self._mode_btns` list
   - Add `self.print_mode = PrintMode()` and `self.pages.addWidget(self.print_mode)`
   - `_set_mode(idx)` is already a generic loop — no change needed
3. No changes needed to `frame_utils.py`, `shapes.py`, or `models.py` unless new logic is required

## Adding a New Region Shape (e.g. heart, hexagon)

1. Add a `Shape` subclass in `shapes.py` (implement the full interface)
2. Register it in `Shape.from_dict()` (deserialize by `type`)
3. Add it to `_SHAPE_ITEMS` and `RegionEditorCanvas._cls_for()` in `ui/frame_manager.py`

## Extending StripEditor

`StripEditor` is shared between SingleMode and BatchMode. Adding controls here affects both modes automatically. Add:
- New UI controls in `StripEditor.__init__`
- New slot-state logic in `_on_slot_selected`
- Signal connections to `canvas.slotSelected`

## PyQt6 Patterns Used in This Project

**Signal/slot connection:**
```python
self.canvas.slotSelected.connect(self._on_slot_selected)  # connect
self.slotSelected.emit(idx)                                # emit
```

**Preventing signal re-entry when updating a control programmatically:**
```python
self.zoom.blockSignals(True)
self.zoom.setValue(v)
self.zoom.blockSignals(False)
```

**Custom painting (used in StripCanvas and PhotoDelegate):**
```python
p = QPainter(pixmap_or_image)
p.setRenderHint(QPainter.RenderHint.Antialiasing)
p.setPen(QPen(QColor(ACCENT), 3))
p.drawRect(rect)
p.end()  # always call end()
```

**Keeping UI responsive during long loops:**
```python
QApplication.processEvents()  # call inside the loop
```

## UI Conventions

- All user-facing text in Vietnamese
- Use `btn_style(color)` for QPushButton styles — never write button QSS inline
- Dark theme tokens: bg=`#1e1e1e`, panel=`#3a3a3a`, accent=`#0078d4`, green=`#107c41`
- Buttons: `ACCENT` for primary actions, `GREEN` for export/save, `#555` for secondary

## Frame PNG Specification

- Size: 880×2650 px (STRIP_ASPECT ≈ 3.011)
- Format: PNG with alpha channel
- Transparent regions (alpha ≤ 16) = photo windows
- Opaque regions = frame decoration/branding
- Place in `frames/` directory — or import via FrameManager (Quản lý khung)
- Window detection is cached in `frames_cache.json` (invalidated by mtime change)
- If auto-detection is wrong, fix it manually in FrameManager; edits persist in `frames_meta.json`

## File That Must NOT Change Without Care

| File | Why |
|------|-----|
| `frame_utils.py` | Changing detect logic may break existing frames/cache |
| `shapes.py` interface | `bounds()/contains()/clip_path()/to_dict()` are relied on by compose + canvas + meta |
| `frames_meta.json` | User data (names + manual regions) — never delete to "reset detection" |
| `models.Slot.__slots__` | Adding fields requires updating all Slot creation sites |
| `constants.SLOTS_PER_PTB` | Changing breaks batch grouping logic in BatchMode |
| `ZOOM_MIN` / `ZOOM_MAX` | Changing shifts slider mapping + clamp behavior |
