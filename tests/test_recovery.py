import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from scripts.drill import Policy, experiment, request, restore, worker


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name) / "A"

    def test_broken_release_only_affects_real_reads(self):
        with worker(self.base) as port:
            self.assertEqual(request(port, "/readyz")[0], 200)
            (self.base / "active.txt").unlink()
            self.assertEqual(request(port, "/livez")[0], 200)
            self.assertEqual(request(port, "/readyz")[0], 503)
            self.assertEqual(request(port, "/")[0], 503)
            restore(self.base)
            self.assertEqual(request(port, "/readyz")[0], 200)

    def test_corrupt_baseline_blocks_overwrite(self):
        with worker(self.base) as port:
            (self.base / "baseline.txt").write_bytes(b"damaged")
            with self.assertRaises(subprocess.CalledProcessError) as error:
                restore(self.base)
            self.assertEqual(error.exception.returncode, 3)
            self.assertEqual(request(port, "/")[0], 200)
            self.assertFalse(list(self.base.glob(".release.*")))

    def test_bad_digest_blocks_restore(self):
        with worker(self.base):
            (self.base / "release.sha256").write_text("invalid")
            with self.assertRaises(subprocess.CalledProcessError) as error:
                restore(self.base)
            self.assertEqual(error.exception.returncode, 2)

    def test_idempotent_restore_and_permissions(self):
        with worker(self.base) as port:
            for _ in range(2):
                restore(self.base)
                active = self.base / "active.txt"
                self.assertEqual(active.stat().st_mode & 0o777, 0o644)
                self.assertEqual(hashlib.sha256(active.read_bytes()).hexdigest(),
                                 (self.base / "release.sha256").read_text().strip())
                self.assertEqual(json.loads(request(port, "/")[1])["release"],
                                 active.read_text().strip())
            self.assertEqual(request(port, "/unknown")[0], 404)

    def test_two_policies_same_fault(self):
        rows = list(experiment())
        for path, count in [("/readyz", 1), ("/livez", 3)]:
            samples = [row for row in rows if row[2] == path]
            self.assertEqual(len(samples), 12)
            self.assertEqual(sum(row[-1] == 503 for row in samples), count)
        self.assertEqual([r[5] for r in rows if r[2] == "/readyz" and r[6] == 1],
                         ["AB", "AB", "B", "B", "B", "AB"])

    def test_single_failure_resets_and_all_unhealthy_fails_open(self):
        other = self.base.parent / "B"
        with worker(self.base) as a, worker(other) as b:
            p = Policy("/readyz", {"A": a, "B": b})
            (self.base / "active.txt").unlink()
            self.assertEqual(p.step()[1], "AB")
            restore(self.base)
            p.step()
            for directory in (self.base, other):
                (directory / "active.txt").unlink()
            self.assertEqual(p.step()[1], "AB")
            _, eligible, requests = p.step()
            self.assertEqual(eligible, "none")
            self.assertEqual(requests, [("A", 503), ("B", 503)])

    def test_wrong_format_even_with_matching_digest(self):
        from linux.server import load_release
        with worker(self.base):
            for payload in (b"", b"release-1", b"release-1.0.0\nextra", b"    "):
                with self.subTest(payload=payload):
                    digest = hashlib.sha256(payload).hexdigest()
                    source = self.base / "baseline.txt"
                    source.write_bytes(payload)
                    (self.base / "release.sha256").write_text(digest + "\n")
                    with self.assertRaisesRegex(ValueError, "invalid release"):
                        load_release(source, digest)
                    previous = (self.base / "active.txt").read_bytes()
                    with self.assertRaises(subprocess.CalledProcessError):
                        restore(self.base)
                    self.assertEqual((self.base / "active.txt").read_bytes(), previous)
