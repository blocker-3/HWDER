"""tools/recomp/symbol_signatures.py on a synthetic main: no game code."""
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from recomp import symbol_signatures as sig  # noqa: E402

MAIN = 0x1000000000
NOP, RET = 0xD503201F, 0xD65F03C0


def movz(reg, k):
    return 0xD2800000 | (k << 5) | reg


def adrp(pc, target, reg=8):
    imm = ((target & ~0xFFF) - (pc & ~0xFFF)) >> 12
    return 0x90000000 | ((imm & 3) << 29) | (((imm >> 2) & 0x7FFFF) << 5) | reg


def add_lo12(target, reg=8):
    return 0x91000000 | ((target & 0xFFF) << 10) | (reg << 5) | reg


def bl(pc, target):
    return 0x94000000 | (((target - pc) // 4) & 0x3FFFFFF)


def build(shift, data_at, c_value=3, a_value=1, e_value=5):
    """Text with FuncA (loads DataD), FuncB (calls FuncA), FuncC and FuncE (twelve words) at 0, 0x20, 0x40, 0x60 plus
    shift; DataD at data_at."""
    a, b, c, e = shift, 0x20 + shift, 0x40 + shift, 0x60 + shift
    words = {a: [adrp(a, data_at), add_lo12(data_at), 0xF9400100, movz(1, a_value), RET],
             b: [movz(0, 7), movz(1, 9), bl(b + 8, a), RET],
             c: [movz(0, c_value), RET],
             e: [movz(k, k) for k in range(10)] + [movz(0, e_value), RET]}
    text = bytearray(struct.pack("<I", NOP) * (0x1000 // 4))
    for at, ws in words.items():
        struct.pack_into(f"<{len(ws)}I", text, at, *ws)
    data = bytearray(0x1000)
    struct.pack_into("<Q", data, data_at - 0x2000, 0x1234)
    header = bytearray(0x100)
    header[:4] = b"NSO0"
    segments = [(0x100, 0, bytes(text)), (0x1100, 0x1000, bytes(0x1000)), (0x2100, 0x2000, bytes(data))]
    for i, (foff, moff, d) in enumerate(segments):
        struct.pack_into("<III", header, 0x10 + 0x10 * i, foff, moff, len(d))
        struct.pack_into("<I", header, 0x60 + 4 * i, len(d))
    functable = "".join(f"{{ 0x{MAIN + x:x}ULL, f }},\n" for x in (a, b, c, e, e + 0x30))
    return bytes(header) + b"".join(d for _, _, d in segments), functable


SYMBOLS = """# synthetic
0x1000000000  FuncA  func hook   # loads DataD
0x1000000040  FuncC  func        # named for logs only
0x1000002010  DataD  data        # read by FuncA
"""


class SymbolSignatures(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        base, functable = build(0, 0x2010)
        (self.dir / "main").write_bytes(base)
        (self.dir / "functable.c").write_text(functable)
        (self.dir / "symbols.txt").write_text(SYMBOLS)
        (self.dir / "extra.txt").write_text("0x1000000020\n0x1000000060\n0x1001000000\n")
        (self.dir / "runtime").mkdir()
        (self.dir / "runtime" / "hooks.cpp").write_text("// calls f_FuncA_orig, reads HW_ADDR_DataD\n")
        made = sig.make(self.dir / "main", self.dir / "functable.c", self.dir / "symbols.txt", self.dir / "extra.txt")
        (self.dir / "signatures.json").write_text(json.dumps(made))
        self.made = made

    def find(self, main, warn=None):
        return sig.find(main, self.dir / "signatures.json", self.dir / "symbols.txt", self.dir / "runtime", warn)

    def test_signatures_hold_no_code_bytes(self):
        text = json.dumps(self.made)
        for word in (movz(0, 7), movz(0, 3)):
            self.assertNotIn(struct.pack("<I", word).hex(), text)

    def test_same_build_gives_the_same_addresses(self):
        symbols, extra = self.find((self.dir / "main").read_bytes())
        self.assertIn("0x1000000000  FuncA  func hook   # loads DataD", symbols)
        self.assertIn("0x1000002010  DataD  data", symbols)
        self.assertEqual(extra, "0x1000000020\n0x1000000060\n0x1001000000\n")

    def test_moved_code_and_data_are_found(self):
        main, _ = build(0x30, 0x2110)
        symbols, extra = self.find(main)
        self.assertIn("0x1000000030  FuncA  func hook   # loads DataD", symbols)
        self.assertIn("0x1000000070  FuncC  func        # named for logs only", symbols)
        self.assertIn("0x1000002110  DataD  data        # read by FuncA", symbols)
        self.assertTrue(symbols.startswith("# Found by tools/recomp/symbol_signatures.py"))
        self.assertEqual(extra, "0x1000000050\n0x1000000090\n0x1001000000\n")

    def test_changed_hook_is_named(self):
        main, _ = build(0x30, 0x2110, a_value=2)
        with self.assertRaisesRegex(sig.NotFound, r"2 of the game's 6 .*: FuncA, DataD$"):
            self.find(main)

    def test_changed_function_the_runtime_uses_is_named(self):
        (self.dir / "runtime" / "hooks.cpp").write_text("f_FuncA_orig(c); f_FuncC(c);\n")
        main, _ = build(0x30, 0x2110, c_value=4)
        with self.assertRaisesRegex(sig.NotFound, r"1 of the game's 6 .*: FuncC$"):
            self.find(main)

    def test_changed_log_only_function_is_left_out(self):
        """The Japanese release changes MainThread_FrameLoop, which only names a function in logs (issue #3)."""
        main, _ = build(0x30, 0x2110, c_value=4)
        warnings = []
        symbols, extra = self.find(main, warnings.append)
        self.assertIn("# not in this version (named for logs only): 0x1000000040  FuncC  func", symbols)
        self.assertIn("0x1000000030  FuncA  func hook", symbols)
        self.assertEqual(warnings, ["FuncC changed in this version; left out"])

    def test_changed_entry_point_is_placed_by_its_first_words(self):
        """The Japanese release changes the code at the tracked entry point 0x100039d1ec (issue #3)."""
        main, _ = build(0x30, 0x2110, e_value=6)
        warnings = []
        symbols, extra = self.find(main, warnings.append)
        self.assertEqual(extra, "0x1000000050\n0x1000000090\n0x1001000000\n")
        self.assertEqual(warnings, ["entry point 0x1000000060 changed in this version; placed at 0x1000000090 by its "
                                    "first words"])

    def test_changed_entry_point_without_its_first_words_is_left_out(self):
        main, _ = build(0x30, 0x2110, e_value=6)
        data = bytearray(main)
        struct.pack_into("<I", data, 0x100 + 0x90, movz(0, 99))  # FuncE's first word
        warnings = []
        symbols, extra = self.find(bytes(data), warnings.append)
        self.assertEqual(extra, "0x1000000050\n0x1001000000\n")
        self.assertEqual(warnings, ["entry point 0x1000000060 changed in this version; left out (a jump to it stops "
                                    "the game and records it)"])


if __name__ == "__main__":
    unittest.main()
