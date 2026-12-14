import json
import unittest
from unittest.mock import patch

from scripts.support import ROOT, LB, TG, analyze, total, collect


class SupportTest(unittest.TestCase):
    def setUp(self):
        self.a, self.b, self.c = json.loads((ROOT / "lab/support-cases.json").read_text()).values()

    def test_empty_data_is_not_zero(self):
        self.assertIsNone(total(self.c[TG]))
        self.assertEqual(total({"Datapoints": [{"Sum": 0}]}), 0)
        self.assertIn("판단 보류", " ".join(analyze(self.c)))

    def test_distinguish_error_sources(self):
        self.assertEqual(total(self.a[TG]), 8)
        self.assertIn("코드는 요청 로그", " ".join(analyze(self.a)))
        self.assertNotIn("ALB가 503", " ".join(analyze(self.a)))
        self.assertIn("등록된 대상이 없음", " ".join(analyze(self.b)))

    @patch("scripts.support.command")
    def test_dimensions_and_no_writes(self, cmd):
        cmd.side_effect = [
            {"target_group_arn": {"value": "arn:aws:elasticloadbalancing:ap-northeast-2:123456789012:targetgroup/lab/abc"},
             "alb_dimension": {"value": "app/lab/123"}},
            self.a["health"], self.a[LB], self.a[TG]
        ]
        with patch("builtins.print"):
            self.assertEqual(collect(), self.a)
        calls = [entry.args for entry in cmd.call_args_list]
        self.assertEqual([c[2] for c in calls], ["output", "describe-target-health",
                                                "get-metric-statistics", "get-metric-statistics"])
        self.assertIn("Name=LoadBalancer,Value=app/lab/123", calls[2])
        self.assertNotIn("Name=TargetGroup,Value=targetgroup/lab/abc", calls[2])
        self.assertIn("Name=TargetGroup,Value=targetgroup/lab/abc", calls[3])
