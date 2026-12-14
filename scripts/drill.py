#!/usr/bin/env python3
"""Run two real HTTP workers. Only the router, thresholds and clock are modeled."""
import contextlib
import csv
import http.client
from pathlib import Path
import selectors
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
LINUX = ROOT / "linux"


def restore(directory):
    return subprocess.run(
        ["bash", str(LINUX / "restore.sh"), str(directory)],
        capture_output=True, text=True, check=True
    )


@contextlib.contextmanager
def worker(directory):
    directory.mkdir()
    shutil.copyfile(LINUX / "release.txt", directory / "baseline.txt")
    shutil.copyfile(LINUX / "release.sha256", directory / "release.sha256")
    restore(directory)
    with subprocess.Popen(
        [sys.executable, "-I", "-B", str(LINUX / "server.py"),
         "--port", "0", "--directory", str(directory)],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True
    ) as process:
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ)
                if not selector.select(timeout=8):
                    raise TimeoutError("worker startup timed out")
            line = process.stdout.readline()
            if not line.startswith("listening "):
                raise RuntimeError("worker did not start")
            yield int(line.split()[1])
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()


def request(port, path):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        return response.status, response.read()
    finally:
        connection.close()


class Policy:
    """Start with two registered, healthy targets. Switch after two opposite probes."""
    def __init__(self, path, ports):
        self.path = path
        self.ports = ports
        self.healthy = dict.fromkeys(ports, True)
        self.streak = dict.fromkeys(ports, 0)

    def step(self):
        probes = {}
        for name, port in self.ports.items():
            probes[name] = request(port, self.path)[0]
            ok = probes[name] == 200
            self.streak[name] = 0 if ok == self.healthy[name] else self.streak[name] + 1
            if self.streak[name] >= 2:
                self.healthy[name] = ok
                self.streak[name] = 0
        eligible = [key for key, ok in self.healthy.items() if ok]
        pool = eligible or list(self.ports)  # model ALB fail-open for all-unhealthy
        events = []
        for i in range(2):
            target = pool[i % len(pool)]
            status, _ = request(self.ports[target], "/")
            events.append((target, status))
        return probes, "".join(eligible) or "none", events


def experiment():
    with tempfile.TemporaryDirectory() as tmp:
        a, b = Path(tmp) / "A", Path(tmp) / "B"
        with worker(a) as port_a, worker(b) as port_b:
            policies = [Policy(path, {"A": port_a, "B": port_b})
                        for path in ("/livez", "/readyz")]
            phases = ["baseline", "corrupt", "isolate", "hold", "restore", "rejoin"]
            for step, phase in enumerate(phases, start=1):
                if phase == "corrupt":
                    (a / "active.txt").write_text("invalid\n")
                if phase == "restore":
                    restore(a)
                for policy in policies:
                    probes, eligible, events = policy.step()
                    for index, (target, status) in enumerate(events, start=1):
                        yield (step, phase, policy.path, probes["A"], probes["B"],
                               eligible, index, target, status)


if __name__ == "__main__":
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["step", "phase", "probe", "probe_a", "probe_b",
                     "healthy", "request", "target", "status"])
    writer.writerows(experiment())
