import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.drill import request, worker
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
        probe.side_effect = [(200, b""), (503, b"")] * 2
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "active.txt").write_bytes(b"ok")
            (base / "release.sha256").write_text(hashlib.sha256(b"ok").hexdigest())
            self.assertEqual(repair(base, 1, log=lambda _: None), "stop: no file mismatch")
        restore.assert_not_called()


class FileFaultTest(unittest.TestCase):
    """Send real requests to the local worker, using disposable files only."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name) / "A"
        self.active = self.base / "active.txt"

    def attempt(self, port):
        return repair(self.base, port, log=lambda _: None)

    @unittest.skipIf(os.geteuid() == 0, "root can often read mode 000")
    def test_permission_denied_keeps_file_and_mode(self):
        with worker(self.base) as port:
            original = self.active.read_bytes()
            self.active.chmod(0)
            try:
                self.assertEqual(request(port, "/livez")[0], 200)
                self.assertEqual(request(port, "/readyz")[0], 503)
                self.assertEqual(request(port, "/")[0], 503)
                self.assertEqual(self.attempt(port), "stop: active.txt (PermissionError)")
                self.assertEqual(self.active.stat().st_mode & 0o777, 0)
            finally:
                self.active.chmod(0o644)
            self.assertEqual(self.active.read_bytes(), original)
            self.assertEqual(request(port, "/")[0], 200)

    def test_missing_active_can_still_be_restored(self):
        with worker(self.base) as port:
            self.active.unlink()
            self.assertEqual(self.attempt(port), "recovered")
            self.assertEqual(request(port, "/")[0], 200)

    def test_missing_digest_stops_repair(self):
        with worker(self.base) as port:
            self.active.write_bytes(b"damaged")
            (self.base / "release.sha256").unlink()
            self.assertEqual(self.attempt(port), "stop: release.sha256 (FileNotFoundError)")
            self.assertEqual(self.active.read_bytes(), b"damaged")

    def test_running_server_still_uses_startup_digest(self):
        with worker(self.base) as port:
            version = b"release-1.0.1\n"
            self.active.write_bytes(version)
            (self.base / "release.sha256").write_text(hashlib.sha256(version).hexdigest())
            self.assertEqual(request(port, "/readyz")[0], 503)
            self.assertEqual(self.attempt(port), "stop: no file mismatch")
            self.assertEqual(self.active.read_bytes(), version)
