"""One-shot file repair in an isolated directory. No system service is installed."""
import hashlib
import os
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
    try:
        digest = (directory / "release.sha256").read_text(encoding="ascii").strip()
    except (OSError, UnicodeError) as error:
        return f"stop: release.sha256 ({type(error).__name__})"
    try:
        current = active.read_bytes()
    except FileNotFoundError:
        # Only a missing active file can be recreated without reading it first.
        current = None
    except OSError as error:
        return f"stop: active.txt ({type(error).__name__})"
    if current is not None and hashlib.sha256(current).hexdigest() == digest:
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
    cases = {
        "healthy": "no action",
        "active": "recovered",
        "both": "stop: Refusing corrupt baseline",
        "permission": "stop: active.txt (PermissionError)",
        "no_digest": "stop: release.sha256 (FileNotFoundError)",
    }
    with tempfile.TemporaryDirectory() as tmp:
        for fault, expected in cases.items():
            print(f"[{fault}]")
            if fault == "permission" and os.geteuid() == 0:
                print("skipped: run as a regular user to reproduce permission denial")
                continue
            base = Path(tmp) / fault
            with worker(base) as port:
                active = base / "active.txt"
                if fault in ("active", "both", "no_digest"):
                    active.write_text("damaged")
                if fault == "both":
                    (base / "baseline.txt").write_text("also damaged")
                if fault == "no_digest":
                    (base / "release.sha256").unlink()
                if fault == "permission":
                    active.chmod(0)
                action = repair(base, port)
                print(action)
                if action != expected:
                    raise RuntimeError(action)
                if fault in ("both", "no_digest") and active.read_text() != "damaged":
                    raise RuntimeError("unverified file was copied")
                if fault == "permission":
                    if active.stat().st_mode & 0o777:
                        raise RuntimeError("repair changed file permissions")
                    # The drill operator restores the known initial mode, not repair().
                    active.chmod(0o644)
                    status = request(port, "/")[0]
                    print(f"operator restored original mode 0644: user={status}")
                    if status != 200:
                        raise RuntimeError("permission reset did not restore service")


if __name__ == "__main__":
    demo()
