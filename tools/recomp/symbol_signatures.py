"""Find the named guest symbols in a build of the game no profile lists (the Japanese release, a later update).

symbols.txt and extra_entries.txt hold addresses of the tested base game. Another build of main (the Japanese
release, GitHub issue #3) has the same code at other addresses. signatures.json, made once from the tested base,
holds for every named function and main extra entry only the length of its function and hashes of its body with
PC-relative fields and ADRP-relative offsets masked (no game bytes). Setup looks for each one in the user's main;
a data symbol follows the ADRP references of a function that uses it. Every hooked function, every function or data
the runtime uses, must be found exactly once with an unchanged body, or the version is refused with the names that
differ: a hook on changed code needs a person. A function only named for logs, or a tracked entry point, whose body
changed is placed by its first words near where its neighbours moved, or left out with a warning (the Japanese
release changes MainThread_FrameLoop and the entry point 0x100039d1ec, GitHub issue #3).

    python tools/recomp/symbol_signatures.py make --base-main <base exefs>/main --functable <base generated>/functable.c
    python tools/recomp/symbol_signatures.py find --main <exefs>/main --out <dir>
"""
import argparse
import bisect
import hashlib
import json
import re
import struct
from pathlib import Path

if __package__:
    from .remap_symbols import MAIN, data_refs, image, normalize
else:
    from remap_symbols import MAIN, data_refs, image, normalize

HERE = Path(__file__).resolve().parent
SIGNATURES = HERE / "signatures.json"
HEAD = 8  # words hashed for the first, coarse search
WINDOW = 32  # bytes either side of a data symbol no function references with ADRP
SYMBOL_LINE = re.compile(r"(\s*)0x([0-9a-fA-F]+)(\s+)(\w+)(\s+)(func|data)(.*)$")


class NotFound(ValueError):
    pass


def coarse(w):
    """Like normalize, without its per-function state: every ADD/LDR/STR immediate is masked. Computed for every
    word of the text once, so a function's first words can be looked up anywhere."""
    if (w & 0x7C000000) == 0x14000000: return w & 0xFC000000
    if (w & 0xFF000010) == 0x54000000: return w & 0xFF00001F
    if (w & 0x7E000000) == 0x34000000: return w & 0xFF00001F
    if (w & 0x7E000000) == 0x36000000: return w & 0xFFF8001F
    if (w & 0x1F000000) == 0x10000000: return w & 0x9F00001F
    if (w & 0x3B000000) == 0x18000000: return w & 0xFF00001F
    if (w & 0x7F800000) == 0x11000000: return w & 0xFFC003FF
    if (w & 0x3B000000) == 0x39000000: return w & 0xFFC003FF
    return w


def _hash(words):
    return hashlib.sha256(struct.pack(f"<{len(words)}I", *words)).hexdigest()[:32]


def _words(img, a, n):
    return struct.unpack_from(f"<{n // 4}I", img, a)


def body(img, a, n):
    """Signature of the function at offset a, n bytes long."""
    return {"len": n, "head": _hash([coarse(w) for w in _words(img, a, min(n, HEAD * 4))]),
            "body": _hash(normalize(_words(img, a, n)))}


def _symbols(path):
    out = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        m = SYMBOL_LINE.match(line)
        if m:
            out.append((m.group(4), int(m.group(2), 16), m.group(6)))
    return out


def _hooked(path):
    """Names marked `hook` in symbols.txt."""
    return {m.group(4) for m in map(SYMBOL_LINE.match, Path(path).read_text(encoding="utf-8").splitlines())
            if m and m.group(7).split("#")[0].split()[:1] == ["hook"]}


def _used(names, runtime):
    """Names the runtime sources refer to (f_<Name>, f_<Name>_orig, HW_ADDR_<Name>)."""
    files = [f for f in sorted(Path(runtime).rglob("*")) if f.suffix in (".c", ".cc", ".cpp", ".h", ".hpp", ".inl")]
    if not files:
        return set(names)  # no runtime sources to look at: every name is needed
    text = "".join(f.read_text(encoding="utf-8", errors="replace") for f in files if f.is_file())
    refs = set(re.findall(r"\b(?:f_|HW_ADDR_)([A-Za-z]\w*)", text))
    return {n for n in names if n in refs or n + "_orig" in refs}


def make(base_main, functable, symbols=HERE / "symbols.txt", extra=HERE / "extra_entries.txt"):
    base, end = image(Path(base_main).read_bytes())
    starts = sorted({int(x, 16) - MAIN for x in re.findall(r"\{ 0x([0-9A-Fa-f]+)ULL", Path(functable).read_text())
                     if MAIN <= int(x, 16) < MAIN + end})
    size = lambda i: (starts[i + 1] if i + 1 < len(starts) else end) - starts[i]

    def func(addr):
        i = bisect.bisect_right(starts, addr - MAIN) - 1
        if i < 0:
            raise SystemExit(f"{addr:#x} is before the first function")
        return {"addr": addr, "at": addr - MAIN - starts[i], **body(base, starts[i], size(i))}

    bodies = [body(base, a, size(i)) for i, a in enumerate(starts)]
    copies = {}
    for b in bodies:
        copies[b["body"]] = copies.get(b["body"], 0) + 1
    refs = {}  # data offset -> [(size, function index, reference index)] of functions that occur once
    for i, a in enumerate(starts):
        if size(i) > 0 and copies[bodies[i]["body"]] == 1:
            for k, d in enumerate(data_refs(base, a, size(i))):
                refs.setdefault(d, []).append((size(i), i, k))
    entries = []
    for name, addr, kind in _symbols(symbols):
        off = addr - MAIN
        if not 0 <= off < len(base):
            raise SystemExit(f"{name}: only main symbols are supported")
        if kind == "func":
            entries.append({"name": name, "kind": "func", **func(addr)})
            continue
        anchors = []
        for n, i, k in sorted(refs.get(off, []))[:3]:
            anchors.append({"ref": k, **bodies[i]})
        entry = {"name": name, "kind": "data", "addr": addr, "anchors": anchors}
        if not anchors:
            # Not reached by a plain ADRP pair (an ADD, then an offset load): the hash of its surrounding bytes,
            # looked for near where the other data moved.
            entry["window"] = hashlib.sha256(base[off - WINDOW:off + WINDOW]).hexdigest()[:32]
        entries.append(entry)
    extras = []
    for x in Path(extra).read_text().split():
        addr = int(x, 16)
        extras.append({"addr": addr, **(func(addr) if 0 <= addr - MAIN < len(base) else {"module": "other"})})
    return {"schema": 1, "base_main_sha256": hashlib.sha256(Path(base_main).read_bytes()).hexdigest(),
            "symbols": entries, "extra": extras}


class Finder:
    """The user's main, with its coarse words, searched for many signatures in one pass per head length."""
    def __init__(self, main, sigs):
        self.img, self.end = image(main)
        words = _words(self.img, 0, self.end - self.end % 4)
        c = struct.pack(f"<{len(words)}I", *map(coarse, words))
        want = {}
        for s in sigs:
            want.setdefault(min(s["len"], HEAD * 4), set()).add(s["head"])
        self.found = {}
        for n, heads in want.items():
            for a in range(0, len(c) - n + 1, 4):
                h = hashlib.sha256(c[a:a + n]).hexdigest()[:32]
                if h in heads:
                    self.found.setdefault((n, h), []).append(a)

    def candidates(self, sig):
        """Function starts whose whole masked body matches the signature."""
        return [a for a in self.found.get((min(sig["len"], HEAD * 4), sig["head"]), [])
                if a + sig["len"] <= self.end and body(self.img, a, sig["len"])["body"] == sig["body"]]


def find(main, sig_path=SIGNATURES, symbols=HERE / "symbols.txt", runtime=HERE.parents[1] / "runtime", warn=None):
    """symbols.txt and extra_entries.txt text for this main, or NotFound naming every symbol that differs. warn gets
    one line for every log-only name or entry point that was placed by its first words or left out."""
    sigs = json.loads(Path(sig_path).read_text(encoding="utf-8"))
    funcs = [s for s in sigs["symbols"] if s["kind"] == "func"] + [e for e in sigs["extra"] if "body" in e]
    anchors = [a for s in sigs["symbols"] for a in s.get("anchors", [])]
    f = Finder(main, funcs + anchors)
    hits = [f.candidates(s) for s in funcs]
    start = lambda s: s["addr"] - MAIN - s["at"]  # the function's start in the tested base
    shifts = sorted(c[0] - start(s) for s, c in zip(funcs, hits) if len(c) == 1)
    if not shifts:
        raise NotFound("none of the game's named functions were found in this version")
    median = shifts[len(shifts) // 2]
    # A function that occurs more than once (identical copies) takes the copy nearest its expected place.
    placed = {id(s): MAIN + min(c, key=lambda a: abs(a - start(s) - median)) + s["at"]
              for s, c in zip(funcs, hits) if c}
    moves = sorted((start(s), placed[id(s)] - MAIN - s["at"] - start(s)) for s in funcs if id(s) in placed)

    def near(s):
        """A changed function placed by its first words: one occurrence within 0x1000 of where the nearest found
        function moved to, else None."""
        if not moves:
            return None
        i = bisect.bisect_left(moves, (start(s),))
        shift = min(moves[max(i - 1, 0):i + 1], key=lambda m: abs(m[0] - start(s)))[1]
        at = [a for a in f.found.get((min(s["len"], HEAD * 4), s["head"]), [])
              if abs(a - start(s) - shift) <= 0x1000]
        return MAIN + at[0] + s["at"] if len(at) == 1 else None

    def changed(s, label):
        """A log-only name or entry point whose body changed: placed by its first words, or left out (None)."""
        addr = near(s)
        if warn:
            warn(f"{label} changed in this version; " + (f"placed at {addr:#x} by its first words" if addr else
                 "left out" + (" (a jump to it stops the game and records it)" if "name" not in s else "")))
        return addr

    required = _hooked(symbols) | _used([s["name"] for s in sigs["symbols"]], runtime)
    new, missing, dropped = {}, [], set()
    for s in sigs["symbols"]:
        if s["kind"] == "func":
            if id(s) in placed:
                new[s["name"]] = placed[id(s)]
            elif s["name"] in required:
                missing.append(s["name"])
            elif addr := changed(s, s["name"]):
                new[s["name"]] = addr
            else:
                dropped.add(s["name"])
            continue
        if "window" in s:
            continue
        votes = set()
        for a in s["anchors"]:
            cands = f.candidates(a)
            for c in cands[:1] if len(cands) == 1 else []:  # an anchor must still occur once
                r = data_refs(f.img, c, a["len"])
                if a["ref"] < len(r):
                    votes.add(r[a["ref"]])
        if len(votes) == 1:
            new[s["name"]] = MAIN + votes.pop()
        else:
            missing.append(s["name"])
    moved = sorted(new[s["name"]] - s["addr"] for s in sigs["symbols"] if s["kind"] == "data" and s["name"] in new)
    for s in sigs["symbols"]:
        if "window" not in s:
            continue
        guess = s["addr"] - MAIN + (moved[len(moved) // 2] if moved else 0)
        at = [a for a in range(max(WINDOW, guess - 0x10000), min(len(f.img) - WINDOW, guess + 0x10000), 4)
              if hashlib.sha256(f.img[a - WINDOW:a + WINDOW]).hexdigest()[:32] == s["window"]]
        if len(at) == 1:
            new[s["name"]] = MAIN + at[0]
        else:
            missing.append(s["name"])
    extras = []
    for e in sigs["extra"]:
        if "body" not in e:
            extras.append(e["addr"])  # another module: the caller checks that module is unchanged
        elif id(e) in placed:
            extras.append(placed[id(e)])
        elif addr := changed(e, f"entry point {e['addr']:#x}"):
            extras.append(addr)
    if missing:
        raise NotFound(f"{len(missing)} of the game's {len(sigs['symbols']) + len(sigs['extra'])} named functions "
                       "and data differ in this version: " + ", ".join(missing))
    lines = ["# Found by tools/recomp/symbol_signatures.py in this build of main (names and notes of symbols.txt)."]
    for line in Path(symbols).read_text(encoding="utf-8").splitlines():
        m = SYMBOL_LINE.match(line)
        if m and m.group(4) in dropped:
            line = "# not in this version (named for logs only): " + line.strip()
        elif m:
            line = f"{m.group(1)}{new[m.group(4)]:#x}{m.group(3)}{m.group(4)}{m.group(5)}{m.group(6)}{m.group(7)}"
        lines.append(line)
    return "\n".join(lines) + "\n", "\n".join(f"{x:#x}" for x in extras) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("make")
    m.add_argument("--base-main", type=Path, required=True)
    m.add_argument("--functable", type=Path, required=True)
    m.add_argument("--out", type=Path, default=SIGNATURES)
    f = sub.add_parser("find")
    f.add_argument("--main", type=Path, required=True)
    f.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    if a.cmd == "make":
        a.out.write_text(json.dumps(make(a.base_main, a.functable), indent=1) + "\n", encoding="utf-8")
        print(f"wrote {a.out}")
    else:
        symbols, extra = find(a.main.read_bytes())
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "symbols.txt").write_text(symbols, encoding="utf-8")
        (a.out / "extra_entries.txt").write_text(extra)
        print(f"wrote {a.out / 'symbols.txt'} and {a.out / 'extra_entries.txt'}")


if __name__ == "__main__":
    main()
