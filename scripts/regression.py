"""Two negative cases from the review. Run from the repository root with Terraform."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from scripts.drill import ROOT, request
from scripts.report import check, read_runs


def package_case(work):
    src = work / "linux"
    shutil.copytree(ROOT / "linux", src)
    (src / "release.txt").write_bytes(b"")
    # Use the real version of the packaging module on a disposable input tree.
    module = ROOT / "infra/modules/bootstrap"
    env = dict(os.environ, TF_DATA_DIR=str(work / "tfdata"))
    terraform = ["terraform", f"-chdir={module}"]
    subprocess.run(terraform + ["init", "-backend=false", "-input=false"],
                   env=env, stdout=subprocess.DEVNULL, check=True)
    result = subprocess.run(terraform + ["plan", "-no-color", "-input=false", "-lock=false",
                                         f"-var=source_dir={src}"],
                            env=env, text=True, capture_output=True)
    if result.returncode:
        if "Expected release-X.Y.Z" not in result.stderr:
            raise RuntimeError(result.stderr)
        print("PASS: empty release rejected during plan (Expected release-X.Y.Z)")
        return True
    print("FAIL: empty release accepted during plan")
    return False


def runtime_case(work):
    import hashlib
    (work / "active.txt").write_bytes(b"")
    (work / "release.sha256").write_text(hashlib.sha256(b"").hexdigest())
    with subprocess.Popen([sys.executable, "-I", "-B", str(ROOT / "linux/server.py"),
                           "--port", "0", "--directory", str(work)],
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) as proc:
        try:
            port = int(proc.stdout.readline().split()[-1])
            statuses = []
            for path in ("/livez", "/readyz", "/"):
                code, body = request(port, path)
                print(path, code, json.loads(body))
                statuses.append(code)
            return statuses == [200, 503, 503]
        finally:
            proc.terminate()


def routing_case():
    with (ROOT / "evidence/requests.csv").open() as source:
        runs = read_runs(source)
    row = runs[1]["/readyz"][34]
    assert (row["phase"], row["sample"], row["available"], row["node"]) == ("broken", 35, 1, "B")
    row.update(node="A", http=503)  # in memory only
    try:
        check(runs)
    except ValueError as exc:
        if "isolated" not in str(exc):
            raise
        print("PASS:", exc)
        return True
    print("FAIL: run 1 sample 35 routed to A after isolation and still passed")
    return False


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        results = [package_case(tmp), runtime_case(tmp), routing_case()]
    sys.exit(0 if all(results) else 1)
