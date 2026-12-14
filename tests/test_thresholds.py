import csv
import unittest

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
