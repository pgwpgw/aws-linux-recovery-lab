from concurrent.futures import ThreadPoolExecutor
import csv
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import shutil
import tempfile
from threading import Event, Thread
import time
import unittest

from scripts.drill import worker
from scripts.proxy import get, running_proxy
from scripts.thresholds import ROOT, check_samples, config


class ThresholdTest(unittest.TestCase):
    def setUp(self):
        with (ROOT / "evidence/thresholds.csv").open() as source:
            self.rows = list(csv.DictReader(source))

    def test_three_distinct_policies(self):
        text = config()
        self.assertEqual(text.count("GET /readyz"), 3)
        for n in (1, 2, 3):
            self.assertEqual(text.count(f"fall {n} rise 2"), 2)
        check_samples(self.rows)

    def test_duplicate_hides_missing_response(self):
        self.rows[3] = self.rows[0].copy()
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            check_samples(self.rows)

    def test_route_while_isolated(self):
        row = next(r for r in self.rows if r["available"] == "1" and r["phase"] == "broken")
        row.update(node="A", http="503")
        with self.assertRaisesRegex(ValueError, "Expected B"):
            check_samples(self.rows)


@unittest.skipUnless(shutil.which("haproxy"), "requires HAProxy")
class InFlightTest(unittest.TestCase):
    def test_slow_response_keeps_request_time_count(self):
        started, release = Event(), Event()

        class SlowA(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                # Hold the first user request. Allow concurrent health checks to fail.
                if self.path == "/" and not started.is_set():
                    started.set()
                    release.wait(timeout=2.5)
                self.send_response(503 if started.is_set() else 200)
                self.end_headers()

        with tempfile.TemporaryDirectory() as tmp, ThreadingHTTPServer(("127.0.0.1", 0), SlowA) as a:
            root = Path(tmp)
            thread = Thread(target=a.serve_forever, daemon=True)
            thread.start()
            try:
                with worker(root / "B") as b, running_proxy(root, a.server_port, b, config()) as port:
                    with ThreadPoolExecutor(max_workers=1) as pool:
                        pending = pool.submit(get, port, "fall1")
                        try:
                            self.assertTrue(started.wait(timeout=1), "first request missed A")
                            deadline = time.monotonic() + 1.8
                            while get(port, "fall1") != ("B", 1, 200):
                                if time.monotonic() >= deadline:
                                    self.fail("A was not removed during its delayed response")
                                time.sleep(0.03)
                        finally:
                            release.set()
                        self.assertEqual(pending.result(), ("A", 2, 503))
            finally:
                a.shutdown()
                thread.join()
