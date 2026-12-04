# CF_ROM_SYNC

> Synchronous ROM

The public GDS is an abstract; ChipFoundry
substitutes protected full geometry at tapeout.

This package ships an SRAM-style PG wrap `CF_ROM_SYNC` around leaf
`CF_ROM_SYNC_core`.

## Overview

`CF_ROM_SYNC` is a SkyWater 130 nm hard-macro synchronous ROM for boot
images, coefficient tables, and fixed firmware. This drop is the 1K×8
macro (10-bit address, 8-bit data). Instantiate `CF_ROM_SYNC`.

Macro size is 160.18 × 90.42 µm (15 µm halo around leaf 130.18 × 60.42 µm).
Customer PG for chip PDN is `vpwr` / `vgnd`. Well taps `vpb` / `vnb` are
tied inside the wrap.

## Installation

```bash
pip install cf-ipm
ipm install CF_ROM_SYNC --version 0.2.5
```

Use `hdl/gl/CF_ROM_SYNC.v` as the customer blackbox, `layout/lef/CF_ROM_SYNC.lef`
for P&R, and `layout/gds/CF_ROM_SYNC.gds` / `layout/mag/CF_ROM_SYNC.mag` for the
public wrap. `CF_ROM_SYNC_core` is the ROM leaf (empty Verilog, pin-only
abstract). ChipFoundry substitutes vault GDS into `CF_ROM_SYNC_core` at tapeout.
0.2.4 adds wafflefill in the leaf GDS so pre-merge density passes, and adds the met3 waffleDrop cover. WaffleDrop still keeps chip fill out of the block.
0.2.5 brings `DO` and `A` out through the halo. The LEF port is the outer 6.9 µm of each stem; the rest of the stem is obstruction.
P&R uses the wrap LEF (`vpwr` / `vgnd` for chip PDN). Liberty in `timing/lib/`
is rewritten onto the wrap cell.

## Features

- Synchronous 1K×8 ROM (`A[9:0]`, `DO[7:0]`)
- Clock `CLK`, enable `EN`, reset `RST`, output enable `OE`
- Customer cell `CF_ROM_SYNC` 160.18 × 90.42 µm (15 µm halo around leaf 130.18 × 60.42 µm)
- Chip PDN is `vpwr` / `vgnd`

## Pinout

Customer documentation includes a pinout of the integration cell only.
Internal schematics and architecture block diagrams are not published.

![CF_ROM_SYNC pinout](doc/generated/CF_ROM_SYNC_pinout.svg)

Pin names and directions match the public wrap (`layout/lef/CF_ROM_SYNC.lef`)
and the blackbox stub (`hdl/gl/CF_ROM_SYNC.v`).

## Pin Description

Directions and widths are taken from the shipped Verilog in `hdl/gl/CF_ROM_SYNC.v`.

| Name | Direction | Width | Description |
|---|---|---:|---|
| `DO` | output | 8 | Synchronous read data. |
| `A` | input | 10 | Address. |
| `EN` | input | 1 | Macro enable. |
| `CLK` | input | 1 | Synchronous clock. |
| `RST` | input | 1 | Reset. |
| `OE` | input | 1 | Output enable. |
| `vpwr` | input | 1 | Core supply. |
| `vgnd` | input | 1 | Ground. |

`CF_ROM_SYNC_core` also has well taps `vpb` / `vnb`. The wrap ties
`.vpb(vpwr)` and `.vnb(vgnd)`. Do not connect those pins at chip level.

In OpenLane / LibreLane, hook chip PDN with
`PDN_MACRO_CONNECTIONS: "u_cf_rom_sync vccd1 vssd1 vpwr vgnd"` and connect
`.vpwr(vccd1)`, `.vgnd(vssd1)` under `USE_POWER_PINS`. Do not list `vpb` /
`vnb` on the wrapper instance.

## Programming

The shipped simulation model is an all-zero image. Build a programmed
simulation model, and the wrap netlist used for integration LVS, with
[doc/PROGRAMMING.md](doc/PROGRAMMING.md). The LVS netlist does not contain
the image.

```bash
python3 scripts/program_cf_rom_sync.py image.hex \
  --sim build/CF_ROM_SYNC_sim.v \
  --lvs build/CF_ROM_SYNC_lvs.v \
  --image-out build/CF_ROM_SYNC.rom
```

Commit `CF_ROM_SYNC.rom` to your project as `rom/CF_ROM_SYNC.rom`. Place and
route still uses `hdl/gl/CF_ROM_SYNC.v`. Do not add the simulation file to
OpenLane `VERILOG_FILES`.

A design with more than one image gives each ROM a tag (`--tag boot`). The tag
is part of the cell names and the image file, `CF_ROM_SYNC__boot` and
`rom/CF_ROM_SYNC__boot.rom`, and `--variant-dir` writes the matching layout
views. See "Several ROMs in one design" in
[doc/PROGRAMMING.md](doc/PROGRAMMING.md).

Before submitting, `cf precheck` checks that every `CF_ROM_SYNC` instance has
its image in `rom/`, and `cf push` uploads `rom/` with the design. See
[Check and push the design](doc/PROGRAMMING.md#check-and-push-the-design).

## Limitations and Open Issues

- Verilog in `hdl/gl/CF_ROM_SYNC.v` is a structural wrap around an empty
  `CF_ROM_SYNC_core` blackbox. Use `verify/beh_model/CF_ROM_SYNC_core.v` for
  ideal functional simulation, not the empty GL stub. That model is a zero
  image. Build a programmed simulation model with
  `scripts/program_cf_rom_sync.py` ([doc/PROGRAMMING.md](doc/PROGRAMMING.md)).
- Liberty lists wrap-cell timing with well taps still present on the leaf
  model. P&R uses the wrap LEF (`vpwr` / `vgnd` only).
- This drop is the 1K×8 macro. Larger catalog densities are not in this
  package.

## IP model

Public `layout/gds` is the abstract (boundary, pins, fill-exclude covers). The full geometry is in the vault and substituted at tapeout. Tagged cells `CF_ROM_SYNC__<tag>` map to `rom/CF_ROM_SYNC__<tag>.rom` in the transfer; they don't need separate vault manifest entries.

Read before changing the IP:
- `chipignite-ip/chipfoundry-ip-packager/REQUIREMENTS.md` and `RELEASE.md`
- `chipignite-platform/tapeout-tools/docs/foundry-delivery/commercial-ip-merge.md`
- `chipignite-platform/tapeout-tools/docs/infineon-ip-packager/SROM_PROGRAM.md`
