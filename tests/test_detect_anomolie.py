import unittest
from unittest.mock import Mock, patch

from scripts import detect_anomolie


class ThresholdAlertTests(unittest.TestCase):
    def test_alerts_once_until_metric_recovers(self):
        active_alerts = set()
        high_usage = [("node-a /", 92.0)]
        recovered_usage = [("node-a /", 70.0)]

        with patch.object(detect_anomolie, "alert_slack") as send_alert:
            with patch("builtins.print"):
                detect_anomolie.update_threshold_alerts(
                    "Disk", high_usage, 90.0, active_alerts
                )
                detect_anomolie.update_threshold_alerts(
                    "Disk", high_usage, 90.0, active_alerts
                )
                detect_anomolie.update_threshold_alerts(
                    "Disk", recovered_usage, 90.0, active_alerts
                )

        self.assertEqual(send_alert.call_count, 2)
        self.assertIn("usage high", send_alert.call_args_list[0].args[0])
        self.assertIn("recovered", send_alert.call_args_list[1].args[0])
        self.assertEqual(active_alerts, set())

    def test_queries_return_values_labeled_by_instance_and_mountpoint(self):
        response = Mock()
        response.json.return_value = {
            "status": "success",
            "data": {
                "result": [
                    {
                        "metric": {"instance": "node-a:9100", "mountpoint": "/data"},
                        "value": [1, "91.5"],
                    }
                ]
            },
        }

        with patch.object(detect_anomolie.requests, "get", return_value=response):
            values = detect_anomolie.get_metric_values("disk_query")

        self.assertEqual(values, [("node-a:9100 /data", 91.5)])


if __name__ == "__main__":
    unittest.main()
