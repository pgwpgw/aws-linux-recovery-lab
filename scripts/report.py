"""Summarize HAProxy responses. Do not infer check timestamps from request samples."""
import argparse
import csv
from pathlib import Path

from scripts.proxy import COLUMNS, PHASES, PROBES


def read_runs(source):
    reader = csv.DictReader(source)
    if tuple(reader.fieldnames or ()) != COLUMNS:
        raise ValueError("Unexpected CSV header")
    runs = {}
    for row in reader:
        run = int(row["run"])
        probe = row["probe"]
        if probe not in PROBES or row["node"] not in ("A", "B"):
            raise ValueError(f"Row {reader.line_num}: unknown probe or backend")
        for key in ("sample", "elapsed_ms", "phase_ms", "available", "http"):
            row[key] = int(row[key])
        runs.setdefault(run, {p: [] for p in PROBES})[probe].append(row)
    if not runs or list(runs) != list(range(1, len(runs) + 1)):
        raise ValueError("Missing run")
    expected = [phase for phase, size in PHASES for _ in range(size)]
    for run, pair in runs.items():
        for probe, rows in pair.items():
            if [r["phase"] for r in rows] != expected or any(
                row["sample"] != i for i, row in enumerate(rows, 1)
            ):
                raise ValueError(f"Run {run} {probe}: incomplete or out-of-order data")
    return runs


def stats(rows):
    def first(phase, count):
        return next((r["phase_ms"] for r in rows
                     if r["phase"] == phase and r["available"] == count), None)

    return (sum(r["http"] == 503 for r in rows),
            sum(r["phase"] == "broken" and r["node"] == "B" for r in rows),
            first("broken", 1), first("restored", 2))


def check(runs):
    """Check behavior, leaving clock jitter and exact failure counts unconstrained."""
    for run, pair in runs.items():
        for probe, rows in pair.items():
            isolated = False
            rejoined = False
            for row in rows:
                phase, count = row["phase"], row["available"]
                where = f"run {run} {probe} sample {row['sample']}"
                if count not in (1, 2):
                    raise ValueError(f"{where}: invalid target count")
                if (probe == "/livez" or phase == "before") and count != 2:
                    raise ValueError(f"{where}: expected both nodes")
                if probe == "/readyz":
                    if phase == "broken" and count == 1:
                        isolated = True
                    if phase == "restored" and count == 2:
                        rejoined = True
                    if isolated and not rejoined and (row["node"] != "B" or count != 1):
                        raise ValueError(f"{where}: A isolated, expected B until recovery")
                    if rejoined and count != 2:
                        raise ValueError(f"{where}: lost a target after recovery")
                broken = row["phase"] == "broken" and row["node"] == "A"
                if row["http"] != (503 if broken else 200):
                    raise ValueError(f"Unexpected response at run {run}, {probe}, sample {row['sample']}")
            if not all({r["node"] for r in rows if r["phase"] == phase} == {"A", "B"}
                       for phase in ("before", "restored")):
                raise ValueError(f"Run {run}: both servers must serve traffic before and after")
        live_errors, _, live_down, _ = stats(pair["/livez"])
        ready_errors, _, down, up = stats(pair["/readyz"])
        if live_down is not None or down is None or up is None or live_errors <= ready_errors:
            raise ValueError(f"Run {run}: expected isolation and recovery on /readyz only")


def describe(runs):
    print("run    live_503  ready_503  B_live  B_ready  down_ms  up_ms")
    for run, pair in runs.items():
        live, b_live, _, _ = stats(pair["/livez"])
        ready, b_ready, down, up = stats(pair["/readyz"])
        print(f"{run:3} {live:11} {ready:10} {b_live:7} {b_ready:8} {str(down):>8} {str(up):>6}")
    for probe in PROBES:
        rows = [r for pair in runs.values() for r in pair[probe]]
        errors, b, _, _ = stats(rows)
        broken = sum(r["phase"] == "broken" for r in rows)
        print(f"{probe:7}  HTTP 503 {errors}/{len(rows)}   B during fault {b}/{broken}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", nargs="?", type=Path, default=Path("evidence/requests.csv"))
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    with args.csv.open(newline="") as source:
        runs = read_runs(source)
    describe(runs)
    if args.check:
        check(runs)


if __name__ == "__main__":
    main()
