# Copper

A portable, single-surface UI toolkit for Binaric. Copper cells are pure: they take data and return a
BUI1 command buffer, layout rects or a new state. Only the entry program holds `(cap window)`.
[COPPER_SPEC.md](COPPER_SPEC.md) is the contract for every cell.

| directory | contents |
| --- | --- |
| `lib/` | the toolkit, all effects `[]`: emitters, tokens, layout, input, widgets, selection controls |
| `backend/` | window (`[ui]`) and SPI panel (`[hw]`) backends for the same command buffer |
| `demo/` | Binaric Workbench: `workbench` and the scripted `wb_soak` |
| `test/`, `tools/` | test cells and cases, manifest generator, parallel test runner |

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
* **ESP32.** The panel backend runs in the simulator only. The device VM allows 8 arguments per call and 8 call
  targets per image, with a 1 KiB arena. See section 8 of the spec.
* **Text** widths are computed for the mono font, because pure cells cannot measure text. Text must be valid UTF-8.
* A frame that outgrows its buffer is cut at the last whole command and reported with `ok = false`.
