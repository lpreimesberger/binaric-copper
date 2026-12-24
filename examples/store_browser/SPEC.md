# Store browser

A read-only browser for Binaric stores, built on Copper. It is a separate project that uses Copper as a
dependency (an imported bundle), not part of the toolkit. `binaric-ui` grants a window and nothing else, so
the app cannot read files: `build.py` indexes the stores beforehand and writes them as data cells.

## Files

| path | |
| --- | --- |
| `build.py` | `build.py [--copper <bundle or repo>] [store dir or project dir]...`; default is Copper's own store. Makes `.build/` from scratch: exports Copper, writes the data cells, imports everything, exports `.build/store_browser.bnr` |
| `app/*.sexpr` | the app. All cells are `effects: []` except the entry `store_browser`, which is `[ui]` |
| `test.py`, `test/` | test runner; fixture data cells, test cells and `cases.json` |
| `.build/` | ignored: generated data cells, store and bundle |

## Data cells (written by `build.py`)

* `sb_libs() -> (bytes)`: library names, one per line, sorted. The project directory name without `binaric-`.
* `sb_lib(i64 k) -> (bytes names, bytes recs, bytes edges, bytes text, bytes orders)`: library `k`; out of range
  gives five empty values. It dispatches lazily (`if`) to one cell per library, `sb_lib_0`, `sb_lib_1`, ...

| value | content |
| --- | --- |
| `names` | the n cell names, sorted by byte value, one per line, no trailing newline |
| `recs` | n records of 32 bytes, each 8 i32 LE: `text_off, text_len, calls_off, calls_n, used_off, used_n, nodes, effects`. Offsets into `text` are bytes; into `edges` they are entry numbers |
| `edges` | u16 LE cell indexes. Calls and used-by lists, each sorted, without duplicates. `0xFFFF` = a cell that has no name in this store |
| `text` | per cell four lines joined by `\n`: arguments, results, effects, first 12 hash digits. Types as in source, e.g. `buf i64 bytes`; `none` when empty; effects are names or `pure` |
| `orders` | two permutations of 0..n as u16 LE: first by `used_n` descending, then by `nodes` descending; ties by index |

`nodes` is the number of `(%` bindings in the canonical source: a size measure, not bytes.

## Screen

* Action bar: title, a library **picker**, Back, Search, and a density button.
* Left: a **segmented** Name / Used / Size, then the **list** of cells in that order. It scrolls.
* Right: a tile with the selected cell: name, arguments, results, badges for effects and size, hash. Under it two
  titled lists side by side, **Calls** and **Used by**. Clicking a row goes to that cell; Back returns
  (the last 16 places, including the library). Unnamed cells show as `(unnamed)` and do nothing.
* Status bar: `library  cell k of n` and the last action.
* Search: the Copper **sheet** over the names of the current library.
* Keyboard: Tab moves between controls and lists, arrows move in a list, Enter follows or opens,
  Backspace goes back when the sheet is closed, Escape closes an overlay, `/` opens search.
* Long text is clipped inside its box, never drawn over a neighbour. Works at 1280x720 and 800x480.
