# ISM Monitor

The [device guide](monitor/README.md) covers PCB, enclosure, firmware, and inputs. This repository preserves device and generator history from the [original hardware repository](https://github.com/squirelworks/international-squirrel-machines/tree/98f5c515602d6a5f3428cb543b7c2596f46ca887/monitor).

## Clean-checkout builds

Use Linux with KiCad 8, its Python bindings and standard libraries, OpenSCAD, CMake, Ninja, the ARM bare-metal toolchain, and the Pico SDK at `a1438df` with its submodules. Set `PICO_SDK_PATH` to that SDK checkout.

```sh
python3 scripts/build_monitor.py
bash monitor/shell/export.sh
cmake -S monitor/firmware -B build -G Ninja -DPICO_BOARD=pico
cmake --build build --target ism_monitor
```

The device generator lives in this repository. Shared `common/kicad` and `scripts/ism_hw` are checked in at the original hardware revision `98f5c515602d6a5f3428cb543b7c2596f46ca887`.

## Migration evidence

Device output parity CI rebuilds the pinned original and this checkout with the same installed tool versions. It checks both fresh ERC and DRC reports, compares CAD with internal IDs normalized, compares the Gerber and drill contents with timestamp fields normalized, and compares BOM, pick-and-place, mechanical exports, and the verified RP2040 UF2. The run publishes tool versions, artifacts, and comparable SHA-256 hashes. The original STEP files are placeholders. This comparison does not establish physical operation or manufacturing readiness.

KiCad 8.0.9 puts pin coordinates on a separate line. The original generator stops at its first power pin with that input. For the CAD comparison, CI applies the same whitespace-only parser fix to the temporary original baseline checkout. The source repository is preserved.
