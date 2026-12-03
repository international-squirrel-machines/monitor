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

Device output parity CI rebuilds the pinned original and this checkout with the same installed tool versions. It requires fresh zero-error ERC and DRC reports. It compares schematic content with internal IDs normalized and PCB objects with independent UUID declarations and their serialization order normalized. It compares Gerber geometry, polarity and attributes with Gerbonara, and drill output with timestamps removed. It also verifies BOM, pick-and-place, oriented STL meshes, STEP files and the RP2040 UF2. The run publishes tool versions, artifacts, and comparable SHA-256 hashes. The original STEP files are placeholders. This comparison does not establish physical operation or manufacturing readiness.

KiCad 8.0.9 wraps power-pin definitions and places the original J2 Amphenol footprint in `Connector_Video`. The original generator fails with those stock libraries. CI applies the same two compatibility changes to a temporary original checkout for the CAD comparison. The shell comparison canonicalizes OpenSCAD's ASCII STL facet order and numeric formatting while preserving every oriented triangle and normal. The STEP and UF2 comparisons remain byte-for-byte.

CI runs the CAD comparison in the official KiCad 8.0.9 image pinned by digest. The firmware and mechanical builds use the Ubuntu runner's toolchain.
