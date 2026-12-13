"""The shipped metadata pipeline catalog: where it lives and a strict reader that proves it is metadata.

The C++ format is in runtime/src/gpu/vk/pipeline_catalog.cpp ("HWDCAT01", schema 1). This reader walks every
field the format has and fails on anything else, so a file that passes holds only resource names, offsets,
sizes, SHA256 identities, translation settings and pipeline state words: no shader code, SPIR-V or cache blob.

    python tools/catalog_file.py [path]   # prints the counts, exits 1 when the file is not a clean catalog
"""
import hashlib
from pathlib import Path, PurePosixPath
import struct
import sys

# Tracked next to the runtime sources; the build copies it next to hwder.exe (CMakeLists.txt).
SHIPPED = "runtime/catalog/pipeline_catalog.bin"
TITLES = {0x0100AE00096EA000: "US/EU", 0x01002AB007FD2000: "JP"}
MAX_BYTES = 16 * 1024 * 1024
MAX_SOURCE = 0x100050
MAX_PROGRAMS, MAX_PIPELINES, KEY_WORDS = 512, 8192, 229
SPIRV_MAGIC = bytes((3, 2, 35, 7))


def shipped_member(name):
    """True for the shipped catalog's path, also under an archive prefix (HWDER-x/... or source/...)."""
    want = PurePosixPath(SHIPPED).parts
    return PurePosixPath(name).parts[-len(want):] == want


def _safe_resource(p):
    if not p or len(p) > 256 or p[0] == "/" or p[-1] == "/":
        return False
    if any(ord(c) < 32 or ord(c) == 127 or c in "\\:" for c in p):
        return False
    return all(part not in ("", ".", "..") for part in p.split("/"))


def check(data):
    """Parse a catalog; return its summary or raise ValueError."""
    if len(data) < 76 or len(data) > MAX_BYTES or data[:8] != b"HWDCAT01":
        raise ValueError("not an HWDCAT01 catalog")
    body, seal = data[:-32], data[-32:]
    if hashlib.sha256(body).digest() != seal:
        raise ValueError("catalog seal mismatch")
    pos = 8

    def take(fmt):
        nonlocal pos
        size = struct.calcsize(fmt)
        if pos + size > len(body):
            raise ValueError("truncated catalog")
        value = struct.unpack_from(fmt, body, pos)
        pos += size
        return value if len(value) > 1 else value[0]

    def flag():
        v = take("<I")
        if v > 1:
            raise ValueError("bad flag")
        return v

    def string(limit):
        nonlocal pos
        n = take("<I")
        if n > limit or pos + n > len(body):
            raise ValueError("bad string")
        s = body[pos:pos + n]
        pos += n
        return s.decode("ascii")

    if take("<I") != 1:
        raise ValueError("unknown catalog schema")
    build, title, game_version = take("<QQI")
    if title not in TITLES:
        raise ValueError(f"unsupported title {title:016X}")
    scope = string(128)
    if not scope or any(ord(c) < 32 or ord(c) == 127 for c in scope):
        raise ValueError("bad scope")
    programs, pipelines = take("<II")
    if programs > MAX_PROGRAMS or pipelines > MAX_PIPELINES:
        raise ValueError("too many records")
    resources, stages = set(), 0
    for _ in range(programs):
        take("<QQ")
        for slot in range(5):
            if not flag():
                if slot == 0:
                    raise ValueError("program without a vertex/first stage")
                continue
            stages += 1
            resource = string(256)
            offset, size = take("<QI")
            take("<32s")
            attributes, render_targets, bound_buffer = take("<QII")
            flag(), flag(), flag()
            bloom_cbuf, bloom_offset = take("<II")
            if (not _safe_resource(resource) or size < 0x60 or size > MAX_SOURCE or size & 7 or offset > 0x40000000
                    or bound_buffer >= 18 or bloom_cbuf >= 18 or bloom_offset > 0xFFFC or bloom_offset & 3
                    or render_targets >> 16):
                raise ValueError("stage field out of range")
            if (any((attributes >> (2 * i)) & 3 > 2 for i in range(32))
                    or any((render_targets >> (2 * i)) & 3 > 2 for i in range(8))):
                raise ValueError("bad attribute type")
            resources.add(resource)
    for _ in range(pipelines):
        if take("<I") >= programs:
            raise ValueError("pipeline names a missing program")
        take(f"<{KEY_WORDS}I")
    if pos != len(body):
        raise ValueError("trailing bytes in catalog")
    if SPIRV_MAGIC in data:
        # Only a coincidence in a hash or state word could match; refuse anyway, a human looks at it.
        raise ValueError("SPIR-V magic found in catalog")
    return {"bytes": len(data), "title": TITLES[title], "game_version": game_version, "scope": scope,
            "programs": programs, "stages": stages, "pipelines": pipelines, "resources": sorted(resources),
            "build": f"{build:016x}"}


def main():
    path = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / SHIPPED)
    try:
        info = check(path.read_bytes())
    except (OSError, ValueError) as e:
        print(f"{path}: {e}", file=sys.stderr)
        return 1
    for k, v in info.items():
        print(f"{k}: {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
