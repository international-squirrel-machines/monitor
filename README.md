# ISM Monitor

USB OSD / HDMI-DDC control board + desk-monitor shell.
Original International Squirrel Machines design.

This repository preserves device and generator history from the
[original hardware repository](https://github.com/squirelworks/international-squirrel-machines/tree/1e7f6c93bb9fa88a6060b67d5cb8532861da5914/monitor).
Device sources live at the repository root (`kicad/`, `fab/`, `firmware/`, `shell/`).

Generate: `python3 scripts/build_monitor.py` — **ERC 0 / DRC 0**.

Video path: commercial LCD scaler sits off-board; this PCB handles OSD buttons,
EDID/DDC, backlight PWM, and panel enable. HDMI TMDS lands are left for the
scaler harness; DDC/HPD/+5V are on this board.

## Shared checkouts

Pin the flattened shared repositories and expose them at the device root:

```sh
git clone https://github.com/international-squirrel-machines/ism-kicad-library \
  --branch main .deps/library
git -C .deps/library checkout 75ca793
ln -sfn .deps/library common

git clone https://github.com/international-squirrel-machines/ism-hardware-build-tools \
  --branch main .deps/build-tools
git -C .deps/build-tools checkout 3b97d05
ln -sfn ../.deps/build-tools/ism_hw scripts/ism_hw
```

`common/` is the library checkout root (`common/kicad/…`). `scripts/ism_hw` comes
from the build-tools checkout root via a relative symlink (so CI docker mounts
can follow it). The device-adapted generator stays at `scripts/build_monitor.py`
(same pattern as `case` / `cpu`).

## Clean-checkout builds

Use Linux with KiCad 8, its Python bindings and standard libraries, OpenSCAD,
CMake, Ninja, the ARM bare-metal toolchain, and the Pico SDK at `a1438df` with
its submodules. Set `PICO_SDK_PATH` to that SDK checkout.

```sh
python3 scripts/build_monitor.py
bash shell/export.sh
cmake -S firmware -B build -G Ninja -DPICO_BOARD=pico
cmake --build build --target ism_monitor
```

## Fab ordering

1. `python3 scripts/build_monitor.py`
2. Upload `fab/ism-monitor-gerbers.zip`
3. SMT: CPL + `BOM.csv`
4. `cd shell && ./export.sh`

### Off-board BOM

- LCD panel + commercial HDMI/LVDS scaler board
- 12 V backlight PSU (or panel-native LED driver)
- M2 screws (4×)
- USB-C cable; HDMI cable

## Flash

```bash
cd firmware
mkdir -p build && cd build && cmake .. && make -j
# copy ism_monitor.uf2 to RPI-RP2
```

VID/PID **0x1209 / 0x000E**.

## Steve interface

| Signal | Module pad | GPIO |
|--------|------------|------|
| BTN_PWR/MENU/UP/DN | 2–5 | GP0–3 |
| BL_PWM / PNL_EN / HPD | 6–8 | GP4–6 |
| I2C SDA/SCL | 9–10 | GP7–8 |
| UART_TX (scaler OSD) | 11 | GP9 |
| USB | 16–17 | DM/DP |

## Host EDID capture check

Run `python inspect_edid.py capture.bin` from the repository root. The tool
expects a complete captured EDID and rejects a bad header, incomplete extension
data, or a block checksum failure. It reports the display manufacturer ID,
product code, EDID version, and extension tags as JSON. It reads an existing
file and does not communicate with the monitor. Extension payload decoding and
physical DDC validation are separate work.

[Linux EDID layout reference](https://github.com/torvalds/linux/blob/master/drivers/video/fbdev/edid.h)

## Migration evidence

Device output parity CI rebuilds the pinned original and this checkout with the
same installed tool versions. It requires fresh zero-error ERC and DRC reports.
It compares schematic content with internal IDs normalized and PCB objects with
independent UUID declarations and their serialization order normalized. It
compares Gerber geometry, polarity and attributes with Gerbonara, and drill
output with timestamps removed. It also verifies BOM, pick-and-place, oriented
STL meshes, STEP files and the RP2040 UF2. The run publishes tool versions,
artifacts, and comparable SHA-256 hashes. The original STEP files are
placeholders. This comparison does not establish physical operation or
manufacturing readiness.

KiCad 8.0.9 wraps power-pin definitions and places the original J2 Amphenol
footprint in `Connector_Video`. The original generator fails with those stock
libraries. CI applies the same two compatibility changes to a temporary original
checkout for the CAD comparison. The shell comparison canonicalizes OpenSCAD's
ASCII STL facet order and numeric formatting while preserving every oriented
triangle and normal. The STEP and UF2 comparisons remain byte-for-byte.

CI runs the CAD comparison in the official KiCad 8.0.9 image pinned by digest.
The firmware and mechanical builds use the Ubuntu runner's toolchain.

## Related

- [#10](https://github.com/squirelworks/international-squirrel-machines/issues/10)
