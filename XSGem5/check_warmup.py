#!/usr/bin/env python3
"""Compare the final two independent shuffled ROIs after doubling training."""
import argparse
from collections import defaultdict
import csv
from pathlib import Path


def miss_percent(row):
    for key in ("cond_misses", "branch_misses"):
        if row.get(key) not in (None, ""):
            return 100 * int(row[key]) / int(row["operations"])
    return None


def assess(rows):
    groups = defaultdict(dict)
    for row in rows:
        if row["variant"] != "shuffled":
            raise ValueError("Use isolated shuffled probe results")
        sites, length = int(row["sites"]), int(row["length"])
        laps, remainder = divmod(int(row["warm_iters"]), length)
        if remainder or laps in groups[sites, length]:
            raise ValueError(f"Invalid or duplicate training length at {sites} x {length}")
        groups[sites, length][laps] = row
    results = []
    for (sites, length), points in sorted(groups.items()):
        lap = max(points)
        last = points[lap]
        status, dc, dm = "needs_pair", None, None
        if lap % 2 == 0 and lap // 2 in points:
            prev = points[lap // 2]
            if any(prev[k] != last[k] for k in ("operations", "iters", "ones")):
                raise ValueError("ROI or checksum differs between warmup probes")
            dc = float(last["cycles_per_op"]) - float(prev["cycles_per_op"])
            dm = None if miss_percent(last) is None else miss_percent(last) - miss_percent(prev)
            tol = max(0.10, 0.02 * float(last["cycles_per_op"]))
            stable_time = abs(dc) <= tol and all(float(r.get("mad_cycles_per_op") or 0) <= tol
                                                  for r in (prev, last))
            status = "plateau" if stable_time and (dm is None or abs(dm) <= .5) else "still_changing"
        results.append(dict(sites=sites, length=length, warm_periods=lap,
                            cycles_per_op=last["cycles_per_op"], misses_pct=miss_percent(last),
                            delta_cycles_per_op=dc, delta_miss_pp=dm, status=status))
    return results


def write(path, rows):
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, rows[0], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("measurements", type=Path, nargs="+", help="probe CSVs from one machine")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    rows = []
    for path in args.measurements:
        with path.open() as f:
            rows.extend(csv.DictReader(f))
    write(args.out, assess(rows))


if __name__ == "__main__":
    main()
