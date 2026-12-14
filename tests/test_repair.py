from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.repair_drill import repair


class RepairTest(unittest.TestCase):
    @patch("scripts.repair_drill.restore")
    @patch("scripts.repair_drill.request")
    def test_transient_failure(self, probe, restore):
        probe.side_effect = [(200, b""), (503, b""), (200, b""), (200, b"")]
        self.assertEqual(repair(None, 1, log=lambda _: None), "no action")
        restore.assert_not_called()

    @patch("scripts.repair_drill.restore")
    @patch("scripts.repair_drill.request", return_value=(503, b""))
    def test_unhealthy_process(self, probe, restore):
        self.assertEqual(repair(None, 1, log=lambda _: None), "no action")
        restore.assert_not_called()

    @patch("scripts.repair_drill.restore")
    @patch("scripts.repair_drill.request")
    def test_matching_hash_is_not_rewritten(self, probe, restore):
        import hashlib
        probe.side_effect = [(200, b""), (503, b"")] * 2
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "active.txt").write_bytes(b"ok")
            (base / "release.sha256").write_text(hashlib.sha256(b"ok").hexdigest())
            self.assertEqual(repair(base, 1, log=lambda _: None), "stop: no file mismatch")
        restore.assert_not_called()
