# Programming CF_ROM_SYNC

`CF_ROM_SYNC` is a 1K×8 synchronous ROM. Address `A[9:0]` selects one of
1024 bytes. `DO[7:0]` is that byte. The image is mask-programmed. The
files in `hdl/gl/` and `verify/beh_model/` do not contain your image.
`verify/beh_model/CF_ROM_SYNC_core.v` reads as all zeros.

`scripts/program_cf_rom_sync.py` checks that image and writes a simulation
model plus the wrap netlist used for integration LVS. It does not edit the
public GDS. The public layout is an abstract, so the image is not drawn
into it.

## Image file

One hex byte per address, starting at address 0. Use 1024 bytes. Blank
lines and comments (`//` or `#`) are ignored. `0x` prefixes are optional.
Several bytes may share a line.

```text
// address 0
a5
00
# address 2
ff 01
```

The example above is only the start of a file. A real image continues
through address 1023.

## Generate the models

```bash
python3 scripts/program_cf_rom_sync.py image.hex \
  --sim build/CF_ROM_SYNC_sim.v \
  --lvs build/CF_ROM_SYNC_lvs.v \
  --image-out build/CF_ROM_SYNC.rom
```

The script prints the SHA-256 of the 1024 bytes. The same digest is
written at the top of both Verilog files. `CF_ROM_SYNC.rom` is the
normalized image: one lowercase byte per line, address 0 first. Commit
that file to your project as `rom/CF_ROM_SYNC.rom`, or let the script place
it with the digest beside it:

```bash
python3 scripts/program_cf_rom_sync.py image.hex --submit .
```

This writes `rom/CF_ROM_SYNC.rom` and `rom/CF_ROM_SYNC.rom.sha256` (the first
field of the line is compared). ChipFoundry programs the protected leaf from
that image when the full geometry is merged, then fills the programmed layout,
so the fill always matches your image. The transfer stops if the design
instantiates `CF_ROM_SYNC` and its image is missing, or if the digest does not
match.

## Several ROMs in one design

Each image needs its own `CF_ROM_SYNC`, because the image is part of the
mask. Give every image a tag of 1 to 16 lowercase letters or digits. The tag
is part of the cell names and of the image file name:

| Tag | Wrap cell | Leaf cell | Image |
| --- | --- | --- | --- |
| none | `CF_ROM_SYNC` | `CF_ROM_SYNC_core` | `rom/CF_ROM_SYNC.rom` |
| `boot` | `CF_ROM_SYNC__boot` | `CF_ROM_SYNC_core__boot` | `rom/CF_ROM_SYNC__boot.rom` |
| `data1` | `CF_ROM_SYNC__data1` | `CF_ROM_SYNC_core__data1` | `rom/CF_ROM_SYNC__data1.rom` |

Layout files keep no instance names, so the cell name is the only thing that
tells ChipFoundry which image belongs to which ROM. The tag must appear on both
the wrap and its leaf. Two instances of the same tagged wrap share one image.
An untagged `CF_ROM_SYNC` and tagged ones can be mixed.

Generate each ROM from its own image. `--variant-dir` writes the LEF, GDS,
gate netlist, and timing views with the tagged names, which are the files to
give place and route for that ROM:

```bash
python3 scripts/program_cf_rom_sync.py boot.hex --tag boot \
  --sim build/CF_ROM_SYNC__boot_sim.v \
  --lvs build/CF_ROM_SYNC__boot_lvs.v \
  --variant-dir build/boot \
  --submit .
```

Instantiate the tagged module (`CF_ROM_SYNC__boot`) in your design and register
`build/boot/lef/CF_ROM_SYNC__boot.lef`, its GDS, and its netlist where you
register `CF_ROM_SYNC` for a single ROM. Do not rename cells by hand. A name
that is not exactly one of the forms above, such as a copy renamed
`CF_ROM_SYNC_core$1`, stops the transfer because it cannot be matched to an
image.

`cf precheck` and the transfer both stop when an image file named like
`rom/CF_ROM_SYNC__x.rom` has no cell using it, which usually means a tag was
renamed in the layout but not in `rom/`. Rename the file to match the instance's
tag, or remove it.

## Check and push the design

Put each image in your project's `rom/` folder, next to the `.sha256` file if you
have one, and then run these from the project:

```bash
cf precheck          # local checks, including the ROM Image check
cf push              # SFTP upload, including rom/
```

The ROM Image check reads the cell names in `gds/user_project_wrapper.gds` and
compares them with `rom/`. It fails when an instance has no image, for example
`CF_ROM_SYNC__boot` without `rom/CF_ROM_SYNC__boot.rom`, and when an image has
no instance. `cf push --dry-run` lists the `rom/` files it would upload.

`cf precheck --remote` runs the checks on the platform against the repository
at `--git-ref` on GitHub, not your local files. Commit and push `rom/` to that
branch first. An image that exists only on your disk is reported as missing.

`cf push --remote` and `cf push --https` do not upload `rom/` yet. When the
project has images they stop with an error rather than upload a design without
them. Use the default `cf push`, which uploads over SFTP.

## Simulation

Compile `build/CF_ROM_SYNC_sim.v` instead of `hdl/gl/CF_ROM_SYNC.v` and
the zero model. It contains `CF_ROM_SYNC` and `CF_ROM_SYNC_core`.

The model is ideal and not silicon-verified:

* `RST` high on `posedge CLK` clears the output register
* `EN` high on `posedge CLK` captures `mem[A]`
* `OE` high drives `DO`; `OE` low is high-Z

Do not add the simulation file to OpenLane `VERILOG_FILES`. Place and
route with `hdl/gl/CF_ROM_SYNC.v` and `layout/lef/CF_ROM_SYNC.lef`.

## LVS

`build/CF_ROM_SYNC_lvs.v` has the same ports and hierarchy as `hdl/gl/`.
`CF_ROM_SYNC` ties the leaf wells (`vpb` to `vpwr`, `vnb` to `vgnd`).
`CF_ROM_SYNC_core` is an empty blackbox.

The public GDS and LEF are abstracts. LVS compares the wrap hierarchy and
pins. It does not check the programmed bytes. Use either `hdl/gl/` or the
generated LVS file against `layout/gds/CF_ROM_SYNC.gds`. Both describe the
same wrap.
