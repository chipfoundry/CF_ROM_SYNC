import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "program_cf_rom_sync.py"
# Split so this file does not itself contain the private names it rejects.
BANNED = (
    "s" + "8srom",
    "s" + "8",
    "infin" + "eon",
    "cyp" + "ress",
    "ps" + "oc",
    "m0" + "s" + "8",
    "ro" + "mb",
    "cp" + "rog",
)


def load_script():
    spec = importlib.util.spec_from_file_location("program_cf_rom_sync", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class ProgramCfRomSyncTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = load_script()

    def test_image_must_be_1024_bytes(self):
        with self.assertRaises(SystemExit):
            self.module.parse_image("aa\n", "image.hex")

    def test_outputs_carry_the_image_and_no_internal_names(self):
        data = [0] * 1024
        data[0] = 0xA5
        data[1023] = 0x5A
        sim = self.module.emit_sim(data)
        lvs = self.module.emit_lvs(data)
        digest = self.module.image_sha256(data)
        self.assertIn("mem[0] = 8'ha5;", sim)
        self.assertIn("mem[1023] = 8'h5a;", sim)
        self.assertIn("module CF_ROM_SYNC_core", sim)
        self.assertIn("module CF_ROM_SYNC ", sim)
        self.assertIn(digest, sim)
        self.assertIn(digest, lvs)
        self.assertIn("module CF_ROM_SYNC_core", lvs)
        self.assertNotIn("mem[", lvs)
        blob = "\n".join(
            [
                SCRIPT.read_text(),
                (ROOT / "doc" / "PROGRAMMING.md").read_text(),
                sim,
                lvs,
                self.module.normalized_image(data),
            ]
        ).lower()
        for word in BANNED:
            self.assertNotIn(word, blob)

    def test_command_writes_the_three_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / "image.hex"
            image.write_text("\n".join(["00"] * 1023 + ["ff"]) + "\n")
            sim = Path(tmp) / "sim.v"
            lvs = Path(tmp) / "lvs.v"
            rom = Path(tmp) / "CF_ROM_SYNC.rom"
            result = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    str(image),
                    "--sim",
                    str(sim),
                    "--lvs",
                    str(lvs),
                    "--image-out",
                    str(rom),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("bytes 1024 sha256", result.stdout)
            self.assertTrue(sim.is_file() and lvs.is_file() and rom.is_file())
            self.assertEqual(len(rom.read_text().splitlines()), 1024)
            self.assertEqual(rom.read_text().splitlines()[-1], "ff")


def run_script(*args):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *map(str, args)],
        capture_output=True,
        text=True,
        check=False,
    )


def gds_names(blob):
    """Structure names and references in a GDS stream: (STRNAME, SNAME)."""
    import struct

    structures, references = [], []
    pos = 0
    while pos + 4 <= len(blob):
        length, rtype = struct.unpack(">HH", blob[pos : pos + 4])
        if length == 0:
            break
        payload = blob[pos + 4 : pos + length]
        if rtype == 0x0606:
            structures.append(payload.rstrip(b"\0").decode())
        elif rtype == 0x1206:
            references.append(payload.rstrip(b"\0").decode())
        pos += length
    return structures, references


def record_types(blob):
    import struct

    types, pos = [], 0
    while pos + 4 <= len(blob):
        length, rtype = struct.unpack(">HH", blob[pos : pos + 4])
        if length == 0:
            break
        types.append(rtype)
        pos += length
    return types


class TaggedInstancesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = load_script()

    def image(self, tmp, fill="00"):
        path = Path(tmp) / "image.hex"
        path.write_text("\n".join([fill] * 1024) + "\n")
        return path

    def test_tag_rules(self):
        for good in ("boot", "a", "data1", "0", "x" * 16):
            self.assertEqual(self.module.check_tag(good), good)
        self.assertIsNone(self.module.check_tag(None))
        for bad in ("", "Boot", "a_b", "a-b", "x" * 17, "a b", "boot__x"):
            with self.assertRaises(SystemExit):
                self.module.check_tag(bad)

    def test_tagged_names_are_whole_names_only(self):
        text = "CF_ROM_SYNC CF_ROM_SYNC_core CF_ROM_SYNC_tt_1.80V_25C"
        self.assertEqual(
            self.module.tagged(text, "boot"),
            "CF_ROM_SYNC__boot CF_ROM_SYNC_core__boot CF_ROM_SYNC_tt_1.80V_25C",
        )
        self.assertEqual(self.module.tagged(text, None), text)

    def test_sim_and_lvs_use_the_tagged_modules(self):
        data = [7] * 1024
        for emit in (self.module.emit_sim, self.module.emit_lvs):
            text = emit(data, "boot")
            self.assertIn("module CF_ROM_SYNC__boot ", text)
            self.assertIn("module CF_ROM_SYNC_core__boot ", text)
            self.assertIn("CF_ROM_SYNC_core__boot u_core", text)
            self.assertIsNone(self.module.NAME.search(text), emit.__name__)

    def test_untagged_output_is_unchanged(self):
        data = [3] * 1024
        self.assertEqual(self.module.emit_sim(data), self.module.emit_sim(data, None))
        self.assertIn("module CF_ROM_SYNC_core (", self.module.emit_lvs(data))

    def test_submit_names_the_image_the_flow_looks_for(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = run_script(self.image(tmp, "a5"), "--tag", "boot", "--submit", Path(tmp) / "proj")
            self.assertEqual(result.returncode, 0, result.stderr)
            rom = Path(tmp) / "proj" / "rom" / "CF_ROM_SYNC__boot.rom"
            self.assertEqual(rom.read_text().splitlines(), ["a5"] * 1024)
            digest = self.module.image_sha256([0xA5] * 1024)
            self.assertEqual(
                Path(str(rom) + ".sha256").read_text(), "%s  CF_ROM_SYNC__boot.rom\n" % digest
            )
            result = run_script(self.image(tmp), "--submit", Path(tmp) / "plain")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((Path(tmp) / "plain" / "rom" / "CF_ROM_SYNC.rom").is_file())
            self.assertTrue((Path(tmp) / "plain" / "rom" / "CF_ROM_SYNC.rom.sha256").is_file())

    def test_variant_dir_has_tagged_views_of_the_wrap_and_leaf(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "boot"
            result = run_script(self.image(tmp), "--tag", "data1", "--variant-dir", out)
            self.assertEqual(result.returncode, 0, result.stderr)
            wrap, leaf = "CF_ROM_SYNC__data1", "CF_ROM_SYNC_core__data1"
            for name in (wrap, leaf):
                for relative in ("lef/%s.lef", "gds/%s.gds", "hdl/gl/%s.v"):
                    self.assertTrue((out / (relative % name)).is_file(), relative % name)
            libs = sorted(p.name for p in (out / "timing" / "lib").glob("*.lib"))
            self.assertEqual(len(libs), 3)
            self.assertTrue(all(name.startswith("CF_ROM_SYNC__data1_") for name in libs), libs)
            # No view still carries an untagged cell name.
            for path in out.rglob("*"):
                if path.is_file() and path.suffix in (".lef", ".v", ".lib"):
                    text = path.read_text()
                    self.assertIsNone(self.module.NAME.search(text), str(path))
            self.assertIn("MACRO %s\n" % wrap, (out / "lef" / (wrap + ".lef")).read_text())
            self.assertIn("END %s\n" % leaf, (out / "lef" / (leaf + ".lef")).read_text())
            self.assertIn("cell (%s)" % wrap, libs and (out / "timing" / "lib" / libs[0]).read_text())
            self.assertIn("library (CF_ROM_SYNC__data1_", (out / "timing" / "lib" / libs[0]).read_text())

    def test_variant_gds_keeps_the_hierarchy_under_the_new_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "v"
            result = run_script(self.image(tmp), "--tag", "boot", "--variant-dir", out)
            self.assertEqual(result.returncode, 0, result.stderr)
            wrap = (out / "gds" / "CF_ROM_SYNC__boot.gds").read_bytes()
            leaf = (out / "gds" / "CF_ROM_SYNC_core__boot.gds").read_bytes()
            self.assertEqual(
                gds_names(wrap),
                (["CF_ROM_SYNC_core__boot", "CF_ROM_SYNC__boot"], ["CF_ROM_SYNC_core__boot"]),
            )
            self.assertEqual(gds_names(leaf), (["CF_ROM_SYNC_core__boot"], []))
            # Only names change: the record types come out in the same order.
            source = (ROOT / "layout" / "gds" / "CF_ROM_SYNC.gds").read_bytes()
            self.assertEqual(record_types(wrap), record_types(source))
            self.assertEqual(len(wrap) % 2, 0)
            try:
                import klayout.db as pya
            except ImportError:
                return
            layout = pya.Layout()
            layout.read(str(out / "gds" / "CF_ROM_SYNC__boot.gds"))
            top = layout.top_cell()
            self.assertEqual(top.name, "CF_ROM_SYNC__boot")
            self.assertEqual([i.cell.name for i in top.each_inst()], ["CF_ROM_SYNC_core__boot"])

    def test_outputs_into_a_missing_directory_are_created(self):
        # The documented commands write into build/, which a new checkout lacks.
        with tempfile.TemporaryDirectory() as tmp:
            result = run_script(
                self.image(tmp),
                "--tag",
                "boot",
                "--sim",
                Path(tmp) / "build" / "CF_ROM_SYNC__boot_sim.v",
                "--lvs",
                Path(tmp) / "build" / "CF_ROM_SYNC__boot_lvs.v",
                "--image-out",
                Path(tmp) / "build" / "CF_ROM_SYNC__boot.rom",
                "--variant-dir",
                Path(tmp) / "build" / "boot",
                "--submit",
                Path(tmp) / ".",
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((Path(tmp) / "build" / "CF_ROM_SYNC__boot_sim.v").is_file())
            self.assertTrue((Path(tmp) / "rom" / "CF_ROM_SYNC__boot.rom").is_file())

    def test_variant_dir_without_a_tag_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = run_script(self.image(tmp), "--variant-dir", Path(tmp) / "v")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("--variant-dir needs --tag", result.stderr)
            self.assertFalse((Path(tmp) / "v").exists())

    def test_bad_tag_is_refused_before_anything_is_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = run_script(self.image(tmp), "--tag", "Boot", "--submit", Path(tmp) / "p")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("not valid", result.stderr)
            self.assertFalse((Path(tmp) / "p").exists())

    def test_tagged_outputs_carry_no_internal_names(self):
        data = [1] * 1024
        blob = "\n".join(
            [self.module.emit_sim(data, "boot"), self.module.emit_lvs(data, "boot")]
        ).lower()
        for word in BANNED:
            self.assertNotIn(word, blob)


if __name__ == "__main__":
    unittest.main()
