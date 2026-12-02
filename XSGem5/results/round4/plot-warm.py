#!/usr/bin/env python3
"""Plot per-PC convergence; show all native repeats and keep time-only M4 separate."""
import csv
from pathlib import Path
import statistics
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from plot import plt, save


def load(path):
    groups = {}
    with path.open() as stream:
        for r in csv.DictReader(stream):
            length = int(r["length"])
            groups.setdefault((int(r["sites"]), length), {}).setdefault(
                int(r["warm_iters"]) // length, []).append(r)
    return groups


def main():
    rv = load(HERE / "warm/kmhv3.csv")
    zen = load(HERE / "warm/zen4-samples.csv")
    m4_dir = HERE / "m4-warm"
    m4 = load(m4_dir / "measurements.csv") if (m4_dir / "measurements.csv").exists() else {}
    common = sorted(rv.keys() & zen.keys())
    fig, axes = plt.subplots(3 if m4 else 2, len(common), figsize=(14, 7 if m4 else 5.1),
                             sharex=True, squeeze=False)
    datasets = [rv, zen] + ([m4] if m4 else [])
    for col, point in enumerate(common):
        last_lap = max(max(data[point]) for data in datasets if point in data)
        ticks = [12, 48, 192, 1536 if last_lap > 768 else 768]
        for n, data in enumerate(datasets):
            ax = axes[n, col]
            medians = []
            laps = sorted(data.get(point, {}))
            for lap in laps:
                group = data[point][lap]
                if n == 2:
                    ys = [float(r["cycles_per_op"]) for r in group]
                else:
                    key = "branch_misses" if n else "cond_misses"
                    ys = [100 * int(r[key]) / int(r["operations"]) for r in group]
                if n == 1:
                    ax.scatter([lap] * len(ys), ys, alpha=.4, s=12, color="#d78a44")
                medians.append(statistics.median(ys))
            ax.plot(laps, medians, "o-", lw=1.4, ms=3, color=["#277390", "#ac542c", "#307653"][n])
            ax.set_xscale("log", base=2)
            ax.set_ylim(bottom=0)
            ax.grid(axis="y", alpha=.25)
            if n == 0:
                ax.set_title(f"{point[0]} PC × {point[1]}")
            if col == 0:
                ax.set_ylabel(["kmhv3  ·  misses (%)", "Zen 4  ·  misses (%)",
                               "M4  ·  cycles / branch"][n])
            if n == len(axes)-1:
                ax.set_xticks(ticks, [str(x) for x in ticks])
                ax.set_xlabel("Warm periods")
    fig.tight_layout()
    save(fig, HERE, "warmup")


if __name__ == "__main__":
    main()
