import configparser
import math
import os
import time
from pathlib import Path

import joblib
import requests

config = configparser.ConfigParser()
config_path = Path(__file__).resolve().with_name("config.ini")
if not config.read(config_path):
    raise FileNotFoundError(f"Monitoring configuration not found: {config_path}")

MODEL_FILE = "aiops_model.joblib"
PROM_URL = config['monitoring']['prometheus_url']
QUERY = config['monitoring']['query']
SLACK_WEBHOOK = config['monitoring']['slack_webhook']
MEMORY_QUERY = config['monitoring']['memory_query']
DISK_QUERY = config['monitoring']['disk_query']
MEMORY_THRESHOLD = config.getfloat('monitoring', 'memory_threshold', fallback=85.0)
DISK_THRESHOLD = config.getfloat('monitoring', 'disk_threshold', fallback=90.0)


def get_metric_values(query: str) -> list[tuple[str, float]] | None:
    """Return finite Prometheus instant-query values with their instance labels."""
    try:
        response = requests.get(
            f"{PROM_URL}/api/v1/query",
            params={"query": query},
            timeout=5
        )
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict) or data.get("status") != "success":
            raise ValueError("Prometheus returned an unsuccessful query response")

        results = data.get("data", {}).get("result", [])
        if not results:
            print("⚠️ No metrics returned for a configured Prometheus query")
            return None

        values = []
        for result in results:
            labels = result.get("metric", {})
            instance = labels.get("instance", "unknown instance")
            mountpoint = labels.get("mountpoint")
            label = f"{instance} {mountpoint}" if mountpoint else instance
            value = float(result["value"][1])
            if math.isfinite(value):
                values.append((label, value))

        if not values:
            print("⚠️ Prometheus returned no finite metric values")
            return None
        return values
    except (
        requests.exceptions.RequestException,
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        AttributeError,
    ) as e:
        print(f"⚠️ Fetch error: {e}")
        return None


def get_cpu() -> float | None:
    """Return the first CPU usage value from the configured Prometheus query."""
    values = get_metric_values(QUERY)
    return values[0][1] if values else None


def alert_slack(message: str) -> None:
    """Send an alert to Slack when a webhook has been configured."""
    if not SLACK_WEBHOOK or SLACK_WEBHOOK == "YOUR_SLACK_WEBHOOK_URL":
        print("⚠️ Slack alert skipped: configure the webhook in config.ini")
        return

    try:
        response = requests.post(
            SLACK_WEBHOOK,
            json={"text": message},
            timeout=5
        )
        response.raise_for_status()
        print("✅ Slack alert sent")
    except requests.exceptions.RequestException as e:
        print(f"⚠️ Slack alert failed: {e}")


def update_threshold_alerts(
    metric_name: str,
    metric_values: list[tuple[str, float]] | None,
    threshold: float,
    active_alerts: set[tuple[str, str]],
) -> None:
    """Send one alert per threshold crossing and a recovery when it clears."""
    if metric_values is None:
        return

    for label, value in metric_values:
        alert_key = (metric_name, label)
        if value >= threshold and alert_key not in active_alerts:
            message = (
                f"🚨 {metric_name} usage high on {label}: {value:.2f}% "
                f"(threshold: {threshold:.2f}%)"
            )
            print(message)
            alert_slack(message)
            active_alerts.add(alert_key)
        elif value < threshold and alert_key in active_alerts:
            message = f"✅ {metric_name} usage recovered on {label}: {value:.2f}%"
            print(message)
            alert_slack(message)
            active_alerts.remove(alert_key)

if __name__ == "__main__":
    if not os.path.exists(MODEL_FILE):
        exit("❌ Model file not found - run train_model.py first")
    if SLACK_WEBHOOK == "YOUR_SLACK_WEBHOOK_URL":
        print("⚠️ Warning: Please configure Slack webhook in config.ini")
        
    model = joblib.load(MODEL_FILE)
    print("✅ AIOps detector started. Monitoring CPU, memory, and disk...")
    active_alerts: set[tuple[str, str]] = set()
    
    while True:
        cpu = get_cpu()
        if cpu is not None:
            pred = model.predict([[cpu]])
            if pred[0] == -1:
                msg = f"🚨 CPU Anomaly Detected: {cpu:.2f}%"
                print(msg)
                alert_slack(msg)
            else:
                print(f"✅ CPU Normal: {cpu:.2f}%")

        update_threshold_alerts(
            "Memory",
            get_metric_values(MEMORY_QUERY),
            MEMORY_THRESHOLD,
            active_alerts,
        )
        update_threshold_alerts(
            "Disk",
            get_metric_values(DISK_QUERY),
            DISK_THRESHOLD,
            active_alerts,
        )
        time.sleep(30)