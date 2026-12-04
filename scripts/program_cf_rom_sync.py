#!/usr/bin/env python3
"""Program a CF_ROM_SYNC 1K×8 image for simulation and LVS.

The image is 1024 data bytes in address order. Address 0 is the first
byte. This writes:

* a simulation Verilog model of CF_ROM_SYNC with those bytes
* an LVS Verilog netlist of the public wrap and empty leaf
* with --tag, copies of the LEF, GDS, gate netlist, and timing views whose
  cell names carry the tag (--variant-dir)

The LVS netlist matches hdl/gl. The public layout is an abstract, so the
mask image is not drawn into it. Submit the normalized image with the
design. ChipFoundry applies that image when the leaf geometry is merged.

One CF_ROM_SYNC per image. A design with several images gives each one a tag
(1-16 lowercase letters or digits). The tag is part of the cell names:
CF_ROM_SYNC__boot wraps CF_ROM_SYNC_core__boot and takes its image from
rom/CF_ROM_SYNC__boot.rom. Without a tag the names and the image are
CF_ROM_SYNC, CF_ROM_SYNC_core, and rom/CF_ROM_SYNC.rom.

Do not add the simulation file to OpenLane VERILOG_FILES.

  python3 scripts/program_cf_rom_sync.py image.hex --tag boot \
      --sim build/CF_ROM_SYNC__boot_sim.v \
      --lvs build/CF_ROM_SYNC__boot_lvs.v \
      --variant-dir build/boot \
      --submit .
"""

import argparse
import hashlib
import re
import struct
import sys
from pathlib import Path


DEPTH = 1024
TOKEN = re.compile(r"^(?:0x)?([0-9a-fA-F]{1,2})$")
ROOT = Path(__file__).resolve().parents[1]
TAG = re.compile(r"^[a-z0-9]{1,16}$")
# CF_ROM_SYNC and CF_ROM_SYNC_core as whole names. CF_ROM_SYNC_tt_1.80V_25C
# (a Liberty library name) is not matched: the underscore joins it to the name.
NAME = re.compile(r"\bCF_ROM_SYNC(_core)?\b")
GDS_STRNAME = 0x0606
GDS_SNAME = 0x1206


def write_text(path, text):
    """Write a file, creating its parent directories (the docs use build/)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def check_tag(tag):
    if tag is not None and not TAG.match(tag):
        raise SystemExit(
            "--tag %r is not valid: use 1-16 lowercase letters or digits" % tag
        )
    return tag


def tagged(text, tag):
    """Rewrite CF_ROM_SYNC and CF_ROM_SYNC_core to CF_ROM_SYNC[_core]__<tag>."""
    if not tag:
        return text
    return NAME.sub(lambda m: "CF_ROM_SYNC%s__%s" % (m.group(1) or "", tag), text)


def tagged_gds(blob, tag):
    """Rename structures and references in a GDS stream, record by record."""
    out = bytearray()
    pos = 0
    while pos < len(blob):
        if pos + 4 > len(blob):
            raise SystemExit("GDS stream is truncated")
        length, rtype = struct.unpack(">HH", blob[pos : pos + 4])
        if length == 0:  # zero padding after ENDLIB
            out += blob[pos:]
            break
        if length < 4 or pos + length > len(blob):
            raise SystemExit("GDS stream has a bad record at byte %d" % pos)
        payload = blob[pos + 4 : pos + length]
        if rtype in (GDS_STRNAME, GDS_SNAME):
            name = tagged(payload.rstrip(b"\0").decode("ascii"), tag).encode("ascii")
            payload = name + (b"\0" if len(name) % 2 else b"")
        out += struct.pack(">HH", 4 + len(payload), rtype) + payload
        pos += length
    return bytes(out)


def variant_files(tag):
    """(source, destination) pairs for the tagged copies of the layout views."""
    pairs = []
    for name in ("CF_ROM_SYNC", "CF_ROM_SYNC_core"):
        new = tagged(name, tag)
        pairs.append((ROOT / "layout" / "lef" / (name + ".lef"), "lef/" + new + ".lef"))
        pairs.append((ROOT / "layout" / "gds" / (name + ".gds"), "gds/" + new + ".gds"))
        pairs.append((ROOT / "hdl" / "gl" / (name + ".v"), "hdl/gl/" + new + ".v"))
    for lib in sorted((ROOT / "timing" / "lib").glob("CF_ROM_SYNC_*.lib")):
        corner = lib.name[len("CF_ROM_SYNC") : -len(".lib")]
        pairs.append((lib, "timing/lib/CF_ROM_SYNC__" + tag + corner + ".lib"))
    return pairs


def write_variant(directory, tag):
    """Write the tagged views under ``directory`` and return the paths written."""
    written = []
    for source, relative in variant_files(tag):
        if not source.is_file():
            raise SystemExit("missing IP file: %s" % source)
        target = Path(directory) / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.suffix == ".gds":
            target.write_bytes(tagged_gds(source.read_bytes(), tag))
        elif source.suffix == ".lib":
            text = source.read_text()
            text = re.sub(
                r"(library\s*\()CF_ROM_SYNC_", lambda m: m.group(1) + "CF_ROM_SYNC__" + tag + "_", text
            )
            target.write_text(tagged(text, tag))
        else:
            target.write_text(tagged(source.read_text(), tag))
        written.append(target)
    return written


def submit_paths(directory, tag):
    """Where the flow looks for an image: rom/CF_ROM_SYNC[__tag].rom and its digest."""
    rom = Path(directory) / "rom" / ("CF_ROM_SYNC%s.rom" % ("__" + tag if tag else ""))
    return rom, Path(str(rom) + ".sha256")


def parse_image(text, path):
    data = []
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.split("//", 1)[0].split("#", 1)[0].strip()
        if not line:
            continue
        for token in line.split():
            match = TOKEN.match(token)
            if match is None:
                raise SystemExit("%s:%d: expected a hex byte, got %r" % (path, lineno, token))
            data.append(int(match.group(1), 16))
    if len(data) != DEPTH:
        raise SystemExit("%s: expected %d bytes, got %d" % (path, DEPTH, len(data)))
    return data


def image_sha256(data):
    return hashlib.sha256(bytes(data)).hexdigest()


def normalized_image(data):
    return "".join("%02x\n" % byte for byte in data)


def emit_sim(data, tag=None):
    digest = image_sha256(data)
    lines = [
        "`timescale 1ns / 1ps",
        "",
        "// Ideal functional model of CF_ROM_SYNC with a programmed 1K×8 image.",
        "// Not silicon-verified. Do not add this file to OpenLane VERILOG_FILES.",
        "// Image sha256: %s" % digest,
        "//",
        "// Assumed protocol:",
        "//   * RST high on posedge CLK clears the output register",
        "//   * EN high on posedge CLK captures mem[A]",
        "//   * OE high drives DO; OE low is high-Z",
        "",
        "module CF_ROM_SYNC_core (",
        "    vpwr,",
        "    vgnd,",
        "    vpb,",
        "    vnb,",
        "    DO,",
        "    A,",
        "    EN,",
        "    CLK,",
        "    RST,",
        "    OE",
        ");",
        "    input vpwr;",
        "    input vgnd;",
        "    input vpb;",
        "    input vnb;",
        "    output [7:0] DO;",
        "    input [9:0] A;",
        "    input EN;",
        "    input CLK;",
        "    input RST;",
        "    input OE;",
        "",
        "    reg [7:0] mem [0:1023];",
        "    reg [7:0] q;",
        "",
        "    initial begin",
    ]
    for address, byte in enumerate(data):
        lines.append("        mem[%d] = 8'h%02x;" % (address, byte))
    lines.extend(
        [
            "        q = 8'h00;",
            "    end",
            "",
            "    always @(posedge CLK or posedge RST) begin",
            "        if (RST)",
            "            q <= 8'h00;",
            "        else if (EN)",
            "            q <= mem[A];",
            "    end",
            "",
            "    assign DO = OE ? q : 8'hzz;",
            "endmodule",
            "",
            "module CF_ROM_SYNC (",
            "    vpwr,",
            "    vgnd,",
            "    DO,",
            "    A,",
            "    EN,",
            "    CLK,",
            "    RST,",
            "    OE",
            ");",
            "    input vpwr;",
            "    input vgnd;",
            "    output [7:0] DO;",
            "    input [9:0] A;",
            "    input EN;",
            "    input CLK;",
            "    input RST;",
            "    input OE;",
            "    CF_ROM_SYNC_core u_core (",
            "        .vpwr(vpwr),",
            "        .vgnd(vgnd),",
            "        .vpb(vpwr),",
            "        .vnb(vgnd),",
            "        .DO(DO),",
            "        .A(A),",
            "        .EN(EN),",
            "        .CLK(CLK),",
            "        .RST(RST),",
            "        .OE(OE)",
            "    );",
            "endmodule",
            "",
        ]
    )
    return tagged("\n".join(lines), tag)


def emit_lvs(data, tag=None):
    digest = image_sha256(data)
    text = """// Integration netlist for LVS. Ports and hierarchy match hdl/gl.
// The public layout is an abstract, so the mask image is not in this netlist.
// Submit the normalized image with the design. Image sha256: %s

module CF_ROM_SYNC_core (
    vpwr,
    vgnd,
    vpb,
    vnb,
    DO,
    A,
    EN,
    CLK,
    RST,
    OE
);
    input vpwr;
    input vgnd;
    input vpb;
    input vnb;
    output [7:0] DO;
    input [9:0] A;
    input EN;
    input CLK;
    input RST;
    input OE;
endmodule

module CF_ROM_SYNC (
    vpwr,
    vgnd,
    DO,
    A,
    EN,
    CLK,
    RST,
    OE
);
    input vpwr;
    input vgnd;
    output [7:0] DO;
    input [9:0] A;
    input EN;
    input CLK;
    input RST;
    input OE;
    CF_ROM_SYNC_core u_core (
        .vpwr(vpwr),
        .vgnd(vgnd),
        .vpb(vpwr),
        .vnb(vgnd),
        .DO(DO),
        .A(A),
        .EN(EN),
        .CLK(CLK),
        .RST(RST),
        .OE(OE)
    );
endmodule
""" % digest
    return tagged(text, tag)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", help="1024 hex bytes in address order")
    parser.add_argument("--sim", help="simulation Verilog output")
    parser.add_argument("--lvs", help="LVS Verilog output")
    parser.add_argument("--image-out", help="normalized image to submit")
    parser.add_argument("--tag", help="name this image: 1-16 lowercase letters or digits")
    parser.add_argument(
        "--variant-dir",
        help="write LEF, GDS, gate netlist, and timing views with tagged cell names (needs --tag)",
    )
    parser.add_argument(
        "--submit",
        metavar="PROJECT",
        help="write rom/CF_ROM_SYNC[__tag].rom and its .sha256 under this project directory",
    )
    args = parser.parse_args(argv)
    tag = check_tag(args.tag)
    if args.variant_dir and not tag:
        raise SystemExit("--variant-dir needs --tag: the untagged names are the shipped views")
    if not (args.sim or args.lvs or args.image_out or args.variant_dir or args.submit):
        raise SystemExit(
            "name at least one of --sim, --lvs, --image-out, --variant-dir, or --submit"
        )

    path = Path(args.image)
    data = parse_image(path.read_text(), path)
    digest = image_sha256(data)
    print("bytes %d sha256 %s" % (len(data), digest))
    if args.sim:
        write_text(args.sim, emit_sim(data, tag))
        print("wrote %s" % args.sim)
    if args.lvs:
        write_text(args.lvs, emit_lvs(data, tag))
        print("wrote %s" % args.lvs)
    if args.image_out:
        write_text(args.image_out, normalized_image(data))
        print("wrote %s" % args.image_out)
    if args.variant_dir:
        for target in write_variant(args.variant_dir, tag):
            print("wrote %s" % target)
    if args.submit:
        rom, sidecar = submit_paths(args.submit, tag)
        rom.parent.mkdir(parents=True, exist_ok=True)
        rom.write_text(normalized_image(data))
        sidecar.write_text("%s  %s\n" % (digest, rom.name))
        print("wrote %s" % rom)
        print("wrote %s" % sidecar)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit as exc:
        code = exc.code
        if code in (None, 0):
            sys.exit(0)
        if isinstance(code, str):
            print(code, file=sys.stderr)
            sys.exit(1)
        raise
