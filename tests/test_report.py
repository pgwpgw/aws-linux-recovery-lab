import io
import unittest

from scripts.drill import ROOT
from scripts.report import check, read_runs, stats


class ProxyReportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trace = (ROOT / "evidence/requests.csv").read_text()

    def test_checked_in_capture(self):
        runs = read_runs(io.StringIO(self.trace))
        check(runs)
        self.assertEqual(len(runs), 5)
        for probe, expected in [("/livez", (75, 75)), ("/readyz", (20, 130))]:
            rows = [r for pair in runs.values() for r in pair[probe]]
            self.assertEqual(len(rows), 300)
            self.assertEqual(stats(rows)[:2], expected)

    def test_missing_last_sample(self):
        with self.assertRaisesRegex(ValueError, "incomplete"):
            read_runs(io.StringIO(self.trace.rsplit("\n", 2)[0]))

    def test_no_rejoin(self):
        runs = read_runs(io.StringIO(self.trace))
        for row in runs[1]["/readyz"]:
            if row["phase"] == "restored":
                row["available"] = 1
        with self.assertRaisesRegex(ValueError, "recovery"):
            check(runs)

    def test_unexpected_503_on_healthy_node(self):
        runs = read_runs(io.StringIO(self.trace))
        runs[1]["/livez"][1]["http"] = 503
        with self.assertRaisesRegex(ValueError, "Unexpected response"):
            check(runs)

    def test_request_leaks_to_isolated_server(self):
        runs = read_runs(io.StringIO(self.trace))
        runs[1]["/readyz"][34].update(node="A", http=503)
        with self.assertRaisesRegex(ValueError, "isolated"):
            check(runs)

    def test_early_return_before_repair(self):
        runs = read_runs(io.StringIO(self.trace))
        runs[1]["/readyz"][34].update(available=2)
        with self.assertRaisesRegex(ValueError, "isolated"):
            check(runs)

    def test_unexpected_drop_after_rejoin(self):
        runs = read_runs(io.StringIO(self.trace))
        runs[1]["/readyz"][-1].update(available=1)
        with self.assertRaisesRegex(ValueError, "after recovery"):
            check(runs)
