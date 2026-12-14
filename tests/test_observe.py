import unittest
from unittest.mock import patch

from scripts.observe import summary, target_health


class ObservationTest(unittest.TestCase):
    def test_delayed_deregistration(self):
        initial = {"a", "b"}
        draining = {"a": "draining", "b": "healthy", "c": "initial"}
        self.assertEqual(summary(draining, initial), (1, 2, 0, 0))
        self.assertEqual(summary({"b": "healthy", "c": "healthy"}, initial), (2, 0, 1, 1))

    @patch("scripts.observe.command")
    def test_cli_response(self, command):
        command.return_value = {"TargetHealthDescriptions": [
            {"Target": {"Id": "a"}, "TargetHealth": {"State": "healthy"}},
            {"Target": {"Id": "b"}, "TargetHealth": {"State": "unhealthy"}},
        ]}
        self.assertEqual(target_health("placeholder"), {"a": "healthy", "b": "unhealthy"})
        self.assertEqual(command.call_args.args[:3], ("aws", "elbv2", "describe-target-health"))
