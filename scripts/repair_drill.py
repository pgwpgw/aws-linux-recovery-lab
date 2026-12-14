"""One-shot file repair in an isolated directory. No system service is installed."""
import hashlib
from pathlib import Path
import subprocess
import tempfile
import time

from scripts.drill import request, restore, worker


def repair(directory, port, log=print):
    for attempt in (1, 2):
        live = request(port, "/livez")[0]
        ready = request(port, "/readyz")[0]
        log(f"probe {attempt}: live={live} ready={ready}")
        if (live, ready) != (200, 503):
            return "no action"
        if attempt == 1:
            time.sleep(0.2)
    active = directory / "active.txt"
    digest = (directory / "release.sha256").read_text().strip()
    if active.is_file() and hashlib.sha256(active.read_bytes()).hexdigest() == digest:
        return "stop: no file mismatch"
    try:
        restore(directory)
    except subprocess.CalledProcessError as error:
        return f"stop: {error.stderr.strip()}"
    ready = request(port, "/readyz")[0]
    user = request(port, "/")[0]
    log(f"after repair: ready={ready} user={user}")
    return "recovered" if (ready, user) == (200, 200) else "stop: escalate"


def demo():
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp) / "A"
        with worker(base) as port:
            for fault, expected in (("healthy", "no action"), ("active", "recovered"),
                                    ("both", "stop: Refusing corrupt baseline")):
                if fault != "healthy":
                    (base / "active.txt").write_text("damaged")
                if fault == "both":
                    (base / "baseline.txt").write_text("also damaged")
                print(f"[{fault}]")
                action = repair(base, port)
                print(action)
                if action != expected:
                    raise RuntimeError(action)
                if fault == "both" and (base / "active.txt").read_text() != "damaged":
                    raise RuntimeError("unverified file was copied")


if __name__ == "__main__":
    demo()
