# Copper v0.1: portable single-surface UI toolkit for Binaric

Status: drafted by Claude from the implementation prompt. **[inv]** marks a value or rule that was
invented for this draft and can be changed freely.

## 1. Rules

1. One surface `(w, h, scale)`. No windows, dragging, z-index or OS widgets.
2. Every cell in `lib/` has effects `[]` and no caps. Only the demo entries declare `[ui]`, and only
   the panel backend in `backend/` declares `[hw]`.
3. A frame is one `bytes` value. It is assembled in one `buf_new` with a running cursor, frozen
   once and sliced once. No `bytes_concat` and no `buf_new` in layout or emit code. Allocation is
   O(1) buffers per frame, and no old frame is kept in loop state.
4. A frame has two parts, in order: `BASE_TILES`, then `OVERLAY`. The offset where the overlay
   starts is returned next to the frame. Every tile sets a scissor before drawing.
5. While an overlay is open it sees input first and consumes it.

## 2. Command buffer: 7 primitives **[inv: the choice of 7]**

The command buffer is the runtime's BUI1 display list (`UI_BEDROCK_v0.21.md` section 4), limited to:

| op | primitive | cell | encoded size |
| --- | --- | --- | --- |
| `01` | CLEAR rgba | `cu_frame_begin` | 5 |
| `02` | RECT x y w h radius rgba | `cu_rect` | 23 |
| `03` | BORDER x y w h radius width rgba | `cu_border` | 25 |
| `04` | LINE x0 y0 x1 y1 width rgba | `cu_line` | 23 |
| `05` | TEXT x y max_w font size rgba len utf8 | `cu_text` | 23 + len |
| `06` | SET_SCISSOR x y w h | `cu_scissor` | 17 |
| `07` | END_SCISSOR | `cu_scissor_end` | 1 |

`08` (blit) is not part of Copper. All integers are little-endian: coordinates `i32`, radius, width,
font, size and len `u16`, colours `u32` `0xRRGGBBAA`. Colours are passed as non-negative `i64`.
Fonts: `0` sans, `1` mono, `2` bold.

### Emit convention

Every emitter takes `(buf b, i64 c, ...)` first and returns `(buf, i64)`: the buffer and new cursor.

* `c > 0`: normal. `c < 0`: the frame overflowed at `-c`; every emitter is then a no-op that returns
  `b` and `c` unchanged.
* A command that does not fit (`c + size > buf_len`) writes nothing and returns `-c`. The frame up to
  `-c` is still valid BUI1, because clips left open at the end of a frame are legal.
* The buffer is zero-filled, so zero bytes need not be written. Each buf op copies the buffer inside
  today's engines (about 8 us at 16 KiB), so emitters must use few buf ops.
* Negative `w`/`h` are clamped to 0. Text must be valid UTF-8, and is passed as `bytes`.

## 3. Core cells

| cell | signature | meaning |
| --- | --- | --- |
| `cu_put_i32` | `(buf b, i64 at, i64 v) -> (buf)` | store low 32 bits LE at `at` (bytes that are 0 are skipped when `0 <= v < 65536`) |
| `cu_put_u16` | `(buf b, i64 at, i64 v) -> (buf)` | store low 16 bits LE |
| `cu_get_i32` | `(bytes b, i64 at) -> (i64)` | signed LE i32, 0 if out of range |
| `cu_frame_begin` | `(i64 cap, i64 bg) -> (buf, i64)` | magic + CLEAR, cursor 9. `cap` outside 64..=65535 becomes 16384 |
| `cu_rect` | `(b, c, x, y, w, h, radius, rgba)` | |
| `cu_border` | `(b, c, x, y, w, h, radius, width, rgba)` | |
| `cu_line` | `(b, c, x0, y0, x1, y1, width, rgba)` | |
| `cu_text` | `(b, c, x, y, max_w, font, size, rgba, bytes text)` | empty text emits nothing; len over 65535 emits nothing |
| `cu_scissor` | `(b, c, x, y, w, h)` | |
| `cu_scissor_end` | `(b, c)` | |
| `cu_frame_end` | `(buf b, i64 c) -> (bool ok, bytes frame)` | freeze + slice `[0, abs c)`; `ok` is `c > 0` |
| `cu_text_w` | `(bytes text, i64 size) -> (i64)` | mono width: `chars * size * 602 / 1000` rounded up; chars = bytes that are not `10xxxxxx` |
| `cu_label` | `(b, c, x, y, w, h, i64 align, i64 font, i64 size, rgba, bytes text)` | one line, vertically centred in the box (line height `size*12/10` rounded up). align 0 left, 1 centre, 2 right, by `cu_text_w`. If the text is wider than `w`: draw the longest whole-character prefix that leaves room for one char, then `…` (UTF-8 `E2 80 A6`) as a second TEXT right after it, left-aligned. Always passes `max_w = 0`. `w` smaller than one char, or `h` smaller than one line, draws nothing |
| `cu_hit` | `(px, py, x, y, w, h) -> (bool)` | half-open box test |
| `cu_clamp` | `(v, lo, hi) -> (i64)` | `lo` wins if `hi < lo` |

### Item lists

Options are one `bytes` value, items separated by `\n`. Empty bytes is 0 items.

| cell | signature |
| --- | --- |
| `cu_item_count` | `(bytes items) -> (i64)` |
| `cu_item` | `(bytes items, i64 idx) -> (bytes)`; empty if out of range |
| `cu_item_at` / `cu_item_end` | `(items, idx) -> (i64 start, i64 end)`; `(items, from) -> (i64)` offset of the next newline or the end. To visit many items, start at `cu_item_at` and step with `cu_item_end`; `cu_item` scans from the start |

## 4. Tokens

`cu_theme(i64 mode) -> (bytes)` is one 128-byte struct: 32 LE u32 slots. mode `0` desktop, else
embedded. `cu_tok(bytes th, i64 slot) -> (i64)` reads a slot, unsigned. Every value is **[inv]**.

| slot | token | value | | slot | token | desktop | embedded |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | bg.base | `0B0F14FF` | | 18 | control_h | 26 | 38 |
| 1 | bg.tile | `121821FF` | | 19 | row_h | 24 | 36 |
| 2 | bg.raised | `1B2430FF` | | 20 | bar_h | 36 | 48 |
| 3 | bg.hover | `243040FF` | | 21 | tile_head_h | 28 | 38 |
| 4 | bg.pressed | `0E141CFF` | | 22 | font | 13 | 16 |
| 5 | border.subtle | `263241FF` | | 23 | font_small | 11 | 13 |
| 6 | border.strong | `3A4A5EFF` | | 24 | pad | 8 | 10 |
| 7 | border.focus | `4C8DFFFF` | | 25 | gap | 6 | 8 |
| 8 | text.primary | `E6EDF5FF` | | 26 | radius | 4 | 6 |
| 9 | text.muted | `8B9BB0FF` | | 27 | focus_w | 1 | 2 |
| 10 | text.disabled | `4F5D70FF` | | 28 | mode | 0 | 1 |
| 11 | accent (cobalt) | `2F6BFFFF` | | 29 | overlay offset | 4 | 4 |
| 12 | accent.soft | `1A2F5CFF` | | 30 | status_h | 24 | 32 |
| 13 | amber | `FFB020FF` | | 31 | reserved | 0 | 0 |
| 14 | ok | `3FB68BFF` | | | | | |
| 15 | danger | `E5534BFF` | | | | | |
| 16 | scrim | `05080CB3` | | | | | |
| 17 | text.on_accent | `FFFFFFFF` | | | | | |

## 5. Layout

A layout is data: a table of 12-byte nodes, node 0 the root, in breadth-first order so that the
children of a node are contiguous and come after it. Build it once with `bytes_concat` of `cu_node`.

`cu_node(i64 kind, i64 sizing, i64 size, i64 pad, i64 gap, i64 first_child, i64 child_count) -> (bytes)`

| offset | field |
| --- | --- |
| 0 | kind: 0 leaf, 1 `:row`, 2 `:column`, 3 `:tile` (a leaf that is scissored) |
| 1 | sizing along the parent's main axis: 0 fixed px, 1 `:flex` weight |
| 2 | size u16 (px or weight) |
| 4 | pad u16 (all four sides) |
| 6 | gap u16 (gutter between children) |
| 8 | first_child u16 |
| 10 | child_count u16 |

`cu_layout(bytes nodes, i64 x, i64 y, i64 w, i64 h) -> (bool ok, bytes rects)` returns 16 bytes per
node: x, y, w, h as i32. It is one forward pass over the nodes writing one `buf` arena; children are
solved from their parent's finished rect. It is only rerun when the size or density changes.

* Content box = rect minus pad, sizes clamped at 0. Cross axis: children fill it.
* `free = max(0, main - gaps - sum of fixed)`. Flex edges are cumulative,
  `edge(k) = free * weight_before(k) / total_weight` (floor), so flex children fill the space exactly.
* Edge clamping: a child never extends past the content box. Its start is clamped to the content
  end, and its size to what is left (possibly 0).
* `ok` is false (and rects empty) for an empty table, a length not a multiple of 12, more than
  1024 nodes, or a child range that is not after its parent or runs past the table.

`cu_rect_get(bytes rects, i64 i) -> (i64 x, i64 y, i64 w, i64 h)`; zeros out of range.

## 6. Input

Normalized events are `(ek, x, y, act)`:

| ek | event | | act | nav action |
| --- | --- | --- | --- | --- |
| 0 | none | | 0 | none |
| 1 | close | | 1 | prev |
| 2 | resize (x=w, y=h) | | 2 | next |
| 3 | pointer move | | 3 / 4 | up / down |
| 4 | pointer down (left) | | 5 / 6 | left / right |
| 5 | pointer up (left) | | 7 | activate |
| 6 | scroll (act = -1 or 1, 0 if dy is 0) | | 8 | cancel |
| 7 | nav (see act) | | 9 | backspace |
| 8 | text (the text travels separately) | | | |

* `cu_event_window(kind, a, b, c) -> (ek, x, y, act)` maps `ui_poll_event`. Tab is next, Shift+Tab
  prev, arrows, Enter activate, Escape cancel, Backspace backspace. Space and other characters come
  only as text (8). Non-left buttons and key-ups give 0. Redraw requested gives 0: it is not a resize,
  so open overlays stay open; just present a frame.
* `cu_event_encoder(delta, pressed, held) -> (ek, x, y, act)`: held gives cancel, else pressed gives
  activate, else delta < 0 prev, > 0 next, 0 none.

## 7. Widgets

State bits: `1` hover, `2` pressed, `4` focus, `8` disabled, `16` active. Hover is ignored in
embedded mode. Focus draws a `border.focus` BORDER of width `focus_w` on the control's rect. All text
uses mono at `font` except titles (bold). `(b, c, th, x, y, w, h)` is written `CTX`; every widget
returns `(buf, i64)` unless stated. Controls are drawn at the rect given; they never exceed it.

| name | cell | after CTX |
| --- | --- | --- |
| `ui:action_bar` | `cu_action_bar` | `bytes title`: raised background, 1px bottom rule, 3px amber mark at the left, bold title |
| `ui:status_bar` | `cu_status_bar` | `bytes left, bytes right`: tile background, 1px top rule, small muted text |
| `ui:tile` | `cu_tile` | `bytes title, i64 state` returns `(buf, i64, ix, iy, iw, ih)`: SET_SCISSOR to the rect, background, 1px border (focus colour if focused), header with bold title and rule. The last four are the padded content box. Must be closed by `cu_tile_end(b, c)` |
| | `cu_tile_box` | `(bytes th, x, y, w, h) -> (ix, iy, iw, ih)`: the same content box without drawing, for hit testing and layout |
| `ui:button` | `cu_button` | `bytes label, i64 state`: active = accent fill, with a second inner ring in text.on_accent when focused |
| `ui:badge` | `cu_badge` | `bytes text, i64 tone`: tone 0 neutral, 1 accent, 2 amber, 3 ok, 4 danger; tinted border and text on raised |
| `ui:toggle` | `cu_toggle` | `bytes label, i64 on, i64 state`: label left, pill track and knob right |
| `ui:list` | `cu_list` | `bytes items, i64 sel, i64 hot, i64 top, i64 state`: rows of row_h from `top`, only whole rows that fit; sel = accent.soft fill with a 2px accent bar; hot (or -1) = hover fill |
| | `cu_list_hit` | `(px, py, x, y, w, h, row_h, top, n) -> (i64)` row index or -1 |
| | `cu_scroll_to` | `(top, idx, vis, n) -> (i64)` smallest change to top that shows idx, clamped to `0..=max(0,n-vis)` |
| `ui:sparkline` | `cu_sparkline` | `bytes samples, i64 rgba`: u8 samples joined by LINEs scaled to the box, baseline rule in border.subtle |

### Selection controls

There is no generic dropdown.

| name | cell | |
| --- | --- | --- |
| `ui:segmented` | `cu_segmented` | CTX `+ bytes items, i64 sel, i64 hot, i64 state`: 2 to 4 equal segments (cumulative rounding), selected = accent fill |
| | `cu_seg_hit` | `(px, py, x, y, w, h, n) -> (i64)` index or -1, the same rounding |
| `ui:cycle` | `cu_cycle` | CTX `+ bytes items, i64 sel, i64 state`: square `↻` well at the left with a rule, current option text |
| | `cu_cycle_step` | `(sel, n, dir) -> (i64)` wraps |
| `ui:picker` | `cu_picker` | CTX `+ bytes items, i64 sel, i64 open, i64 state`: field with `▾` (`▴` when open); open draws the focus border |
| | `cu_picker_place` | `(ax, ay, aw, ah, sw, sh, n, row_h, offset) -> (x, y, w, h, i64 flipped)` |
| | `cu_tray` | CTX `+ bytes items, i64 sel, i64 hi, i64 top` in OVERLAY: SET_SCISSOR, raised background, 1px border.focus, rows inset 1px, `✓` on sel, hi filled with bg.hover, END_SCISSOR |
| | `cu_picker_event` | below |
| `ui:sheet` | `cu_sheet_place` | `(sw, sh, row_h, bar_h) -> (x, y, w, h, lx, ly, lw, lh)`: centred modal and its list box |
| | `cu_sheet` | `(b, c, th, sw, sh, bytes title, bytes items, bytes filter, i64 sel, i64 hi, i64 top)`: scrim, panel, bold title, filter line, filtered rows |
| | `cu_sheet_event` | below |
| | `cu_filter_count` / `cu_filter_nth` | `(items, filter) -> (i64)` / `(items, filter, k) -> (i64)` original index or -1. Case-insensitive (ASCII) substring; empty filter matches all |
| | `cu_filter_window` | `(items, filter, i64 first, i64 cnt) -> (i64 total, bytes win)`: count and visible matches in one pass; 12 bytes per match: index, start, length as i32. Use this, not `cu_filter_nth` per row |

**Placement.** Tray width = `max(aw, 160)` clamped to `sw - 2*offset`; height = `n*row_h + 2`. Below the anchor at
`ay + ah + offset` if it fits above `sh - offset`; else above at `ay - offset - h` if that is
`>= offset` (`flipped` 1); else the larger side with the height cut to whole rows. If neither side
holds one row, it covers the anchor, one row high, clamped inside. x is `ax`
clamped so the tray stays in `offset ..= sw - offset`. The result is always inside the surface. The anchor's
top and bottom are first clamped to the surface. `flipped` is 1 whenever the tray is above.

**Sheet size [inv].** Width `clamp(sw*6/10, min(280, sw-16), sw-16)`, height `clamp(sh*8/10, min(120, sh-16),
sh-16)`, centred. Title line `bar_h`, filter line `row_h`, then the list, inset 8 px at the sides and bottom and
cut to whole rows.

**Segments.** Edge `j` of a segmented control is `floor(j*w/n)`, for both drawing and hit testing.

**`cu_picker_event`** `(open, hi, sel, top, n, ek, px, py, act, tx, ty, tw, th, row_h) ->
(open, hi, sel, top, bool consumed)`. Closed: everything unchanged, `false`. Open: resize closes it
with `false`; none and close leave it open with `false`; every other event is consumed. Move inside sets `hi`. Down
inside selects and closes; down outside closes only, and does not click through. prev/up/left and next/down/right move
`hi` with wrap and keep it visible; activate selects `hi` and closes; cancel closes; scroll moves `top` within range.

**`cu_sheet_event`** `(open, hi, sel, top, bytes filter, bytes items, ek, px, py, act, bytes text,
lx, ly, lw, lh, mx, my, mw, mh, row_h) -> (open, hi, sel, top, bytes filter, bool consumed)`. As the picker, with
`hi` and `top` in filtered rows, `sel` an original index, "outside" meaning outside the modal box
`mx..mh` (a down inside it but off the list does nothing), `text` appended to the filter (at most 32 bytes)
and backspace removing its last whole character; both reset `hi` and `top` to 0. activate with
no match does nothing. Text that would pass 32 bytes is refused whole. In both event cells `open` is an `i64` 0/1, and
scroll works wherever the pointer is.

## 8. Backends

A backend is one cell: it takes its own cap and the frame, and returns
`(cap, bool ok, i64 err)`. Nothing else in Copper knows about a device.

| backend | cell | effect |
| --- | --- | --- |
| desktop (binaric-ui) | `backend/cu_present_window`: `((cap window), bytes) -> ((cap window), bool, i64)` | `ui` |
| ESP32 SPI panel | `backend/cu_present_panel`: `((cap display:0), bytes) -> ((cap display:0), bool, i64)` | `hw` |

The panel backend walks the same bytes with the pure `cu_cmd` decoder, keeps a scissor stack,
intersects every rect, converts to RGB565 and draws with `fill_rect` and `draw_text/2`. Radii are
drawn square, alpha is a threshold at 128 (the scrim is opaque). Text is smooth mono at its real size, 8 to
64 px, in the widths that `cu_text_w` computes; every font id draws as mono.

`cu_cmd(bytes frame, i64 at) -> (i64 next, i64 op, i64 x, i64 y, i64 w, i64 h, i64 p, i64 q, i64 rgba, bytes text)`:
`next` is -1 at the end or on a malformed command. For LINE `w,h` are x1,y1; `p` is radius, line
width or font; `q` is border width or text size; for TEXT `w` is max_w.
`cu_rgb565(i64 rgba) -> (i64)`. `cu_isect(x,y,w,h, cx,cy,cw,ch) -> (x,y,w,h)`.

### Device status

The panel backend runs in the simulator and on ESP32-S3 hardware (Freenove FNK0104, 240x320) with the
[binaric-esp32](https://github.com/lpreimesberger/binaric-esp32) kernel v0.4.0 or later: earlier kernels refuse
`draw_text/2`. One full redraw of its `examples/copper` takes 120 ms. That kernel builds the device VM
(`binaric-embed`) with `wide-calls`: 16 arguments, call targets and nested calls. Without that feature the VM allows
8, which is too few for Copper.

Limits per app on that kernel: 64 cells, 8,128 bytes per compiled cell, 65,536 bytes in all, 160 registers per
cell, a 16 KiB arena and 100,000 fuel per tick. An app there is a tick, not an event loop, and the Workbench is too
big. The `embedded` density is therefore verified on the desktop at 800x480.

## 9. Demo: Binaric Workbench

`demo/workbench.sexpr` `[ui]`, `((cap window)) -> ((cap window))`. Everything else is pure:

* `wb_init(i64 w, i64 h) -> (bytes state)`: embedded when `w <= 800` or `h <= 480`.
* `wb_update(bytes state, ek, x, y, act, bytes text) -> (bytes state, bool quit)`.
* `wb_layout(bytes state) -> (bytes rects)`; `wb_frame(bytes state, bytes rects) -> (bool ok, bytes frame, i64 overlay_at)`.

Action bar: title, `ui:segmented` (Cells / Graph / Trace), density `ui:toggle`. Tiles: **Cell
Registry** (list, "Find cell" button opening the 12+ item `ui:sheet`), **Inspector** (badges, `ui:cycle` engine,
`ui:picker` target, Run button), **Telemetry / Hardware** (sparkline, live toggle, `ui:picker` for the
sensor at the bottom of the tile, so its tray must flip). Status bar at the bottom. Quit on close,
or Escape with no overlay open.

## 10. Verification

* `binaric project test`: layout resize and clamping, every hit test, picker placement and events.
* Every presented frame returns `(true, 0)`; interp and BIRC frames are byte-identical over a script
  of hover, click, drag, keyboard, encoder and resize events.
* Soak of 200+ frames: frame size bounded, fuel per frame constant.
* Screenshots with `binaric-ui --screenshot` at 1280x720 and 800x480: idle, pressed, picker open, sheet open.
