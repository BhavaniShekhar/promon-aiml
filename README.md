# promon-aiml
Prometheus Monitoring Enable with AI and ML

## Monitored system signals

The detector evaluates CPU anomalies with the trained model and checks memory
and filesystem usage from Prometheus. Memory alerts default to 85% usage and
disk alerts to 90%; adjust `memory_threshold` and `disk_threshold` in
`scripts/config.ini` to tune them. A threshold alert is sent once until usage
falls below the threshold, when a recovery message is sent.

Prometheus scrapes the `node_exporter` service configured in
`config/prometheus.yaml`. The Compose node exporter host mounts are intended
for Linux hosts. On Windows with Docker Desktop, node exporter reports the
Docker Linux environment rather than Windows host metrics; use
`windows_exporter` if Windows host usage is the target.

## Linux load-test use cases

These commands temporarily add load to a Linux machine. Run them only on a
test machine you control, watch its resource usage, and stop if it becomes
unresponsive. The load stops automatically after the stated timeout; the disk
test removes its temporary file on exit. Do not run these commands against a
production host.

### Before testing

1. Start Prometheus and Node Exporter:

   ```bash
   docker compose up -d prometheus node_exporter
   ```

2. Confirm Node Exporter is being scraped. Open
   `http://localhost:9090/targets` and check that `node_exporter` is **UP**.
3. Ensure the anomaly detector has a trained `aiops_model.joblib` and its
   dependencies installed. Run it from the `scripts` directory in a separate
   terminal. If running the detector directly on the Linux host, set
   `prometheus_url = http://localhost:9090` in `scripts/config.ini`; the
   default `http://prometheus:9090` is for a container on the Compose network.
4. Run one test case at a time. The detector polls every 30 seconds, so keep
   each load active long enough for at least one poll. Reduce the test duration
   if the host becomes slow.

### CPU anomaly

Uses one CPU core for up to 45 seconds. `timeout` stops the loop automatically;
press `Ctrl+C` to stop it sooner.

```bash
timeout 45s bash -c 'while :; do :; done'
```

CPU notifications are based on the trained Isolation Forest model, not a fixed
percentage threshold. A notification depends on the training data and current
host load; sustained high CPU may not be classified as an anomaly if the model
was trained on similar values.

### Memory threshold alert

Requires `stress-ng`. This example requests 256 MiB for at most 60 seconds and
releases it when the command exits. If `stress-ng` is not installed, install
it using your Linux distribution's package manager before testing.

```bash
stress-ng --vm 1 --vm-bytes 256M --timeout 60s --metrics-brief
```

Memory alerts default to 85%. The test only sends an alert if system memory
usage crosses the configured `memory_threshold` in `scripts/config.ini`. Do
not increase the allocation blindly; check available memory first with
`free -h`, and use a smaller `--vm-bytes` value on limited machines.

### Disk threshold alert

This allocates a temporary 256 MiB file in the current filesystem, checks that
at least 512 MiB is free first, and removes the file when the command exits
(including on `Ctrl+C`). It requires `fallocate`.

```bash
set -eu
available_kib=$(df -Pk . | awk 'NR == 2 {print $4}')
if [ "$available_kib" -lt 524288 ]; then
  echo "Need at least 512 MiB free in this filesystem; refusing disk test."
  exit 1
fi
test_file=$(mktemp ./promon-disk-test.XXXXXX)
trap 'rm -f -- "$test_file"' EXIT INT TERM
fallocate -l 256M "$test_file"
echo "Temporary disk file allocated; monitoring for up to 60 seconds."
sleep 60
```

Disk alerts default to 90%. The test sends an alert only if the filesystem
reported by Node Exporter crosses `disk_threshold`. The monitored mount must
be the filesystem where the temporary file was created; check its mount and
usage with `df -h .`. The Prometheus query excludes temporary and virtual
filesystems.

### Confirm alerts and recovery

During each test, check the detector output and the configured Slack channel.
To verify a recovery notification, let the command finish and wait for the
next detector poll; memory is released and the disk test removes its file
automatically. If no alert appears, confirm the exporter target is **UP**, the
metric query returns data in Prometheus at `http://localhost:9090/graph`, and
the configured threshold was actually crossed. Restore any thresholds changed
for testing afterward.
