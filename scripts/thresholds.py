"""Compare one, two and three failed checks against the same faulty server."""
import argparse
import csv
from pathlib import Path

from scripts.drill import ROOT
from scripts.proxy import COLUMNS, conduct

POOL = ("fall1", "fall2", "fall3")


def config():
    text = (ROOT / "lab/haproxy.cfg.in").read_text()
    front = text.split("    use_backend", 1)[0]
    common = text.split("\nbackend readiness\n", 1)[1]
    if common.count("fall 2") != 2 or "GET /readyz" not in common:
        raise ValueError("Review the readiness template before comparing thresholds")
    selection = "".join(f"    use_backend {pool} if {{ req.hdr(X-Lab-Probe) -m str {pool} }}\n"
                        for pool in POOL)
    backends = "".join(f"\nbackend {pool}\n" + common.replace("fall 2", f"fall {n}")
                       for n, pool in enumerate(POOL, 1))
    return front + selection + backends


def run(path, count):
    path.parent.mkdir(exist_ok=True, parents=True)
    with path.open("w", newline="") as target:
        writer = csv.writer(target, lineterminator="\n")
        writer.writerow(("fault_ms",) + COLUMNS)
        for ticks in (3, 30):
            phases = (("before", 10), ("broken", ticks), ("restored", 20))
            for row in conduct(count, phases=phases, probes=POOL, config_text=config()):
                writer.writerow((ticks * 100,) + row)


def check_samples(rows):
    """Check per-run observations without requiring a short outage to be detected."""
    runs = {int(row["run"]) for row in rows}
    if not runs or runs != set(range(1, len(runs) + 1)):
        raise ValueError("Missing run")
    expected = {}
    for duration in (300, 3000):
        phases = ["before"] * 10 + ["broken"] * (duration // 100) + ["restored"] * 20
        for run in runs:
            for pool in POOL:
                for sample, phase in enumerate(phases, 1):
                    expected[(duration, run, pool, sample)] = phase
    for row in rows:
        key = (int(row["fault_ms"]), int(row["run"]), row["probe"], int(row["sample"]))
        if expected.pop(key, None) != row["phase"]:
            raise ValueError(f"Duplicate or unexpected sample {key}")
        if row["node"] not in ("A", "B") or row["available"] not in ("1", "2"):
            raise ValueError(f"Unknown server or availability at {key}")
        if row["available"] == "1" and row["node"] != "B":
            raise ValueError(f"Expected B during isolation at {key}")
        broken = row["phase"] == "broken" and row["node"] == "A"
        if row["http"] != ("503" if broken else "200"):
            raise ValueError(f"Unexpected response at {key}")
    if expected:
        raise ValueError(f"Missing sample {next(iter(expected))}")


def summarize(path):
    with path.open() as source:
        rows = list(csv.DictReader(source))
    check_samples(rows)
    print("fault_ms  fall  errors/broken  isolated/runs  B_only_after_fix")
    for duration in (300, 3000):
        for i, name in enumerate(POOL, 1):
            group = [r for r in rows if int(r["fault_ms"]) == duration and r["probe"] == name]
            runs = {r["run"] for r in group}
            isolated = {r["run"] for r in group if r["available"] == "1"}
            broken = [r for r in group if r["phase"] == "broken"]
            lost = sum(r["http"] == "503" for r in broken)
            delayed = sum(r["available"] == "1" and r["node"] == "B" and r["phase"] == "restored" for r in group)
            print(f"{duration:8}  {i:4}  {lost:5}/{len(broken):<6}  "
                  f"{len(isolated):8}/{len(runs):<4}  {delayed:>8}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--runs", type=int, default=5)
    p.add_argument("--read", type=Path)
    args = p.parse_args()
    out = args.read or ROOT / "private/thresholds.csv"
    if not args.read:
        if args.runs < 1:
            p.error("runs must be positive")
        run(out, args.runs)
    summarize(out)
