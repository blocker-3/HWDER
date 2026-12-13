"""Synthetic catalogs only: no game, keys or recorded catalog is read."""
import hashlib
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import catalog_file  # noqa: E402
import first_run  # noqa: E402
import make_dist  # noqa: E402

US, JP = 0x0100AE00096EA000, 0x01002AB007FD2000


def catalog(title=US, resource=b"data/stage/terrain/S001-Terrain.bin.gz", pipelines=2, words=229, tail=b""):
    """Encodes schema 1 the way pipeline_catalog.cpp does: one program with one stage."""
    scope = b"title+stage-1"
    out = bytearray(b"HWDCAT01") + struct.pack("<I", 1)
    out += struct.pack("<QQI", 0x1234, title, 0) + struct.pack("<I", len(scope)) + scope
    out += struct.pack("<II", 1, pipelines) + struct.pack("<QQ", 0x55, 0x66)
    out += struct.pack("<I", 1) + struct.pack("<I", len(resource)) + resource
    out += struct.pack("<QI", 0x31, 0x98) + bytes(range(32))
    out += struct.pack("<QII", 0, 0, 2) + struct.pack("<IIIII", 1, 0, 0, 0, 0)
    out += struct.pack("<I", 0) * 4
    for _ in range(pipelines):
        out += struct.pack("<I", 0) + struct.pack(f"<{words}I", *range(words))
    out += tail
    return bytes(out) + hashlib.sha256(out).digest()


class CatalogFileTest(unittest.TestCase):
    def test_accepts_both_titles(self):
        for title, name in ((US, "US/EU"), (JP, "JP")):
            info = catalog_file.check(catalog(title))
            self.assertEqual((info["title"], info["programs"], info["pipelines"]), (name, 1, 2))

    def test_rejects_other_titles_and_extra_bytes(self):
        bad = [catalog(US | 0x800), catalog(words=228), catalog(tail=b"\0" * 4), catalog(resource=b"../x"),
               catalog()[:-1] + b"\0", catalog(resource=b"data/x\x03\x02\x23\x07.bin")]
        for data in bad:
            with self.assertRaises(ValueError):
                catalog_file.check(data)

    def test_shipped_member(self):
        self.assertTrue(catalog_file.shipped_member(catalog_file.SHIPPED))
        self.assertTrue(catalog_file.shipped_member("source/" + catalog_file.SHIPPED))
        self.assertFalse(catalog_file.shipped_member("runtime/pipeline_catalog.bin"))
        self.assertTrue(make_dist.safe_member("HWDER-x/" + catalog_file.SHIPPED))
        self.assertFalse(make_dist.safe_member("HWDER-x/runtime/catalog/pipeline_warmup.bin"))
        self.assertTrue(make_dist.project_member(catalog_file.SHIPPED))

    def test_release_files_check_the_catalog(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / catalog_file.SHIPPED
            target.parent.mkdir(parents=True)
            target.write_bytes(catalog(tail=b"code"))
            with self.assertRaises(ValueError):
                make_dist.release_files(root, lambda p: [catalog_file.SHIPPED])

    def test_publish_catalog(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, play = Path(tmp) / "kit", Path(tmp) / "play"
            play.mkdir()
            self.assertIsNone(first_run.publish_catalog(root, play))
            source = root / catalog_file.SHIPPED
            source.parent.mkdir(parents=True)
            source.write_bytes(catalog(JP))
            target = first_run.publish_catalog(root, play)
            self.assertEqual(target.read_bytes(), source.read_bytes())
            self.assertEqual(sorted(p.name for p in play.iterdir()), ["pipeline_catalog.bin"])
            source.write_bytes(catalog(tail=b"code"))
            with self.assertRaises(ValueError):
                first_run.publish_catalog(root, play)
            self.assertEqual(target.read_bytes(), catalog(JP))


if __name__ == "__main__":
    unittest.main()
