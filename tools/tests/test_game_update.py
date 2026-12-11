"""Which update title Setup accepts: the 1.0.1 update of either region's release. No game, keys or network."""
from pathlib import Path
import sys
import types
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    import cryptography  # noqa: F401  (setup's private Python has it; a plain Python may not)
except ImportError:  # update_title needs no crypto: stand in for the imports game_update makes at load
    ciphers = types.ModuleType("cryptography.hazmat.primitives.ciphers")
    ciphers.Cipher = ciphers.algorithms = ciphers.modes = None
    sys.modules.setdefault("nx_extract", types.ModuleType("nx_extract"))
    for name in ("cryptography", "cryptography.hazmat", "cryptography.hazmat.primitives"):
        sys.modules.setdefault(name, types.ModuleType(name))
    sys.modules["cryptography.hazmat.primitives.ciphers"] = ciphers
import game_update as g


def ticket(title):
    return {title.to_bytes(8, "big") + bytes(8): bytes(16)}


class UpdateTitle(unittest.TestCase):
    def test_each_region_update_is_accepted(self):
        for title in (0x0100AE00096EA800, 0x01002AB007FD2800):
            self.assertEqual(g.update_title(ticket(title)), title)

    def test_base_game_ticket_is_refused(self):
        with self.assertRaisesRegex(ValueError, "tickets found: 0100AE00096EA000"):
            g.update_title(ticket(0x0100AE00096EA000))

    def test_no_tickets(self):
        with self.assertRaisesRegex(ValueError, r"tickets found: none"):
            g.update_title({})

    def test_update_without_tickets_is_known_by_its_content_meta(self):
        """A standard-crypto dump of the Japanese update has no ticket (GitHub issue #3)."""
        self.assertEqual(g.update_title({}, [0x01002AB007FD2800]), 0x01002AB007FD2800)

    def test_base_game_without_tickets_is_refused(self):
        with self.assertRaisesRegex(ValueError, "Not the game's update: .*content meta titles: 01002AB007FD2000"):
            g.update_title({}, [0x01002AB007FD2000])

    def test_tickets_win_over_content_meta(self):
        with self.assertRaisesRegex(ValueError, "tickets found: 0100AE00096EA000"):
            g.update_title(ticket(0x0100AE00096EA000), [0x01002AB007FD2800])

    def test_both_regions_at_once_are_refused(self):
        tickets = {**ticket(0x0100AE00096EA800), **ticket(0x01002AB007FD2800)}
        with self.assertRaisesRegex(ValueError, "more than one region"):
            g.update_title(tickets)


if __name__ == "__main__":
    unittest.main()
