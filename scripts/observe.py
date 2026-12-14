#!/usr/bin/env python3
"""Read-only sampler for an already deployed lab. No instance IDs go into the CSV."""
import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]


def command(*args):
    return json.loads(subprocess.check_output(args, cwd=ROOT, timeout=45))


def target_health(arn):
    data = command("aws", "elbv2", "describe-target-health",
                   "--target-group-arn", arn, "--region", "ap-northeast-2",
                   "--output", "json", "--no-cli-pager")
    return {x["Target"]["Id"]: x["TargetHealth"]["State"]
            for x in data["TargetHealthDescriptions"]}


def summary(states, baseline):
    healthy = {k for k, v in states.items() if v == "healthy"}
    return (len(healthy), len(states) - len(healthy), len(healthy - baseline),
            len(baseline - states.keys()))


def status(url):
    try:
        with urllib.request.urlopen(url + "/", timeout=4) as response:
            return response.status
    except urllib.error.HTTPError as err:
        return err.code
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        return "network_error"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--samples", type=int, default=61)
    parser.add_argument("--interval", type=int, default=10)
    args = parser.parse_args()
    if args.samples < 1 or args.interval < 1:
        parser.error("samples and interval must be positive")
    outputs = command("terraform", "-chdir=infra", "output", "-json")
    arn = outputs["target_group_arn"]["value"]
    url = outputs["url"]["value"]
    baseline = target_health(arn)
    if len(baseline) != 2 or set(baseline.values()) != {"healthy"}:
        sys.exit("Start with exactly two healthy targets.")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["utc", "elapsed_s", "healthy", "other", "new_healthy",
                     "original_absent", "http_status"])
    start = time.monotonic()
    for i in range(args.samples):
        states = target_health(arn) if i else baseline
        writer.writerow([datetime.now(timezone.utc).isoformat(timespec="seconds"),
                         round(time.monotonic() - start, 1), *summary(states, set(baseline)),
                         status(url)])
        sys.stdout.flush()
        if i + 1 < args.samples:
            time.sleep(args.interval)


if __name__ == "__main__":
    main()
