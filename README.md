# Copper

A portable, single-surface UI toolkit for Binaric. Copper cells are pure: they take data and return a
BUI1 command buffer, layout rects or a new state. Only the entry program holds `(cap window)`.
[COPPER_SPEC.md](COPPER_SPEC.md) is the contract for every cell.

| directory | contents |
| --- | --- |
| `lib/` | the toolkit, all effects `[]`: emitters, tokens, layout, input, widgets, selection controls |
| `backend/` | window (`[ui]`) and SPI panel (`[hw]`) backends for the same command buffer |
| `examples/hello/` | the smallest app: one file, one button |
| `examples/store_browser/` | a real app: browse the cells of your Binaric projects |
| `demo/` | Binaric Workbench: `workbench` and the scripted `wb_soak` |
| `test/`, `tools/` | test cells and cases, manifest generator, parallel test runner |

## Use Copper in your app

You need `binaric` and `binaric-ui`. In your project folder:

```sh
BASE=https://lpreimesberger.github.io/binaric-copper
RAW=https://raw.githubusercontent.com/lpreimesberger/binaric-copper/main
mkdir -p keys
curl -fsS -o keys/author.bpub.json $RAW/keys/author.bpub.json
curl -fsS -o keys/catalog.bpub.json $RAW/keys/catalog.bpub.json
curl -fsS -o hello.sexpr $RAW/examples/hello/hello.sexpr
binaric git init
binaric pkg get d330227ca04ca3303d74d0ba31b67f207725f0b8c671b6077db85fb6a218e023/binaric-copper \
  --index $BASE --trust keys/author.bpub.json --catalog-trust keys/catalog.bpub.json
binaric-ui run hello.sexpr --store .binaric --width 480 --height 160
```

The package has 55 public cells and no effects. Start from `hello.sexpr`, then read
[COPPER_SPEC.md](COPPER_SPEC.md) for every cell's signature. The shape of an app is always the same:

1. `ui_poll_event`, then `cu_event_window` to turn it into a Copper event.
2. Update your own state. Test the pointer with `cu_hit`; keep focus and selection as plain numbers.
3. `cu_frame_begin`, widgets (each takes and returns the buffer and cursor), `cu_frame_end`, `ui_present`.

Bigger apps put layout in `cu_layout` and draw a tile with `cu_tile`, then place content with `cu_tile_box`.
Export large apps to a `.bnr` and run that. It starts and runs faster than the store.

## Run the demo

Export a bundle first, and use a Binaric build that caches compiled callees (`4b5557e` or later). BIRC, the
default engine, is the fast one. Avoid `--engine interp` with the store: it reloads every called cell.

```sh
for d in lib backend demo; do binaric project import-dir $d; done
mkdir -p dist && binaric store export workbench -o dist/workbench.bnr
binaric-ui run dist/workbench.bnr --root workbench --width 1280 --height 720
binaric-ui run dist/workbench.bnr --root workbench --width 800 --height 480   # embedded density
```

`binaric-ui` is built from `crates/binaric-ui` in the Binaric repo. Tab, Enter, Escape and the arrow
keys reach everything; "Roomy" switches density.

## Test

```sh
for d in lib backend demo test; do binaric project import-dir $d; done
python3 tools/manifest.py    # writes binaric.json from lib/ and test/cases_*.json
python3 tools/test.py        # every test on BIRC and interp
```

`binaric project test` works too, but is much slower and has a fixed fuel limit, so the tests listed
in `test/heavy.json` are left out of `binaric.json`.

## Known limits

* **Speed.** One Workbench step (input, layout and frame) takes about 15 ms on BIRC and 75 ms on interp. Binaric
  builds before `4b5557e` recompile a callee on every call, which makes BIRC about 7 times slower. Both engines
  copy a `buf` on every operation.
* **ESP32.** Copper's cells run unmodified on an ESP32-S3 with the
  [binaric-esp32](https://github.com/lpreimesberger/binaric-esp32) kernel v0.3.0 or later; its `examples/copper` is a
  small app. An app there has at most 64 cells, so the Workbench does not fit. Panel text uses the 5x7 font, which
  is wider than the mono font Copper lays out for, so centred labels sit off-centre.
* **Text** widths are computed for the mono font, because pure cells cannot measure text. Text must be valid UTF-8.
* A frame that outgrows its buffer is cut at the last whole command and reported with `ok = false`.
