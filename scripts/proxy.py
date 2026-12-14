"""Send paired requests through HAProxy while the release on A is broken."""
import argparse
from contextlib import contextmanager
import csv
import http.client
from pathlib import Path
import socket
from string import Template
import subprocess
import sys
import tempfile
import time

from scripts.drill import ROOT, restore, worker

PROBES = ("/livez", "/readyz")
COLUMNS = ("run", "phase", "sample", "elapsed_ms", "phase_ms",
           "probe", "node", "available", "http")
# Samples per policy at 100 ms spacing. Leave time for two good checks on recovery.
PHASES = (("before", 10), ("broken", 30), ("restored", 20))


def get(port, check):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        conn.request("GET", "/", headers={"X-Lab-Probe": check})
        response = conn.getresponse()
        response.read()
        node = response.getheader("X-Lab-Node")
        count = response.getheader("X-Lab-Count")
        if node not in ("A", "B") or count not in ("1", "2"):
            raise RuntimeError(f"Missing HAProxy observations for {check}, HTTP {response.status}")
        return node, int(count), response.status
    finally:
        conn.close()


def wait_for_listener(process, port):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("HAProxy exited during startup")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return
        except OSError:
            time.sleep(0.05)
    raise TimeoutError("HAProxy listener not ready")


def one_run(run, active_dir, port, phases, probes):
    start = time.monotonic()
    sample = 0
    for phase, size in phases:
        if phase == "broken":
            (active_dir / "active.txt").write_bytes(b"invalid\n")
        if phase == "restored":
            restore(active_dir)
        changed = time.monotonic()
        for i in range(size):
            time.sleep(max(0, changed + i / 10 - time.monotonic()))
            sample += 1
            # Alternate client order. The proxy owns both health checks and routing.
            for probe in (probes if sample % 2 else probes[::-1]):
                node, available, status = get(port, probe)
                now = time.monotonic()
                yield (run, phase, sample, round((now - start) * 1000),
                       round((now - changed) * 1000), probe, node, available, status)
        time.sleep(max(0, changed + size / 10 - time.monotonic()))


@contextmanager
def running_proxy(root, a, b, config_text=None):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    template = Template(config_text or (ROOT / "lab/haproxy.cfg.in").read_text())
    config = root / "haproxy.cfg"
    config.write_text(template.substitute(A=a, B=b, FRONT=port))
    with subprocess.Popen(["haproxy", "-db", "-f", str(config)],
                          stdout=sys.stderr) as proc:
        try:
            wait_for_listener(proc, port)
            yield port
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()


def conduct(runs, *, phases=PHASES, probes=PROBES, config_text=None):
    with tempfile.TemporaryDirectory(prefix="recovery-") as tmp:
        root = Path(tmp)
        with worker(root / "A") as a, worker(root / "B") as b:
            with running_proxy(root, a, b, config_text) as port:
                for run in range(1, runs + 1):
                    # Move the failure relative to the 500 ms health check timer.
                    time.sleep(0.11)
                    yield from one_run(run, root / "A", port, phases, probes)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=5)
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("runs must be positive")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(COLUMNS)
    writer.writerows(conduct(args.runs))
