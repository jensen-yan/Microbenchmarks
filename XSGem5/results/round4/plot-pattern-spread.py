#!/usr/bin/env python3
"""Show paired Zen 4 process-level spread alongside the single kmhv3 ROI."""
from collections import defaultdict
import csv
from pathlib import Path
import statistics
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from plot import plt, save


def pairs(source, counter):
    groups = defaultdict(dict)
    with source.open() as stream:
        for r in csv.DictReader(stream):
            if r["suite"] == "pattern":
                k = (int(r["sites"]), int(r["length"]), int(r.get("repeat", 0)))
                groups[k][r["variant"]] = r
    values = defaultdict(list)
    for (n, length, _), group in sorted(groups.items()):
        sh, alt = group["shuffled"], group["alternating"]
        assert sh["operations"] == alt["operations"] and sh["ones"] == alt["ones"]
        values[n, length].append(100 * (int(sh[counter]) - int(alt[counter])) / int(sh["operations"]))
    return values


def main():
    rv = pairs(HERE / "kmhv3/measurements.csv", "cond_misses")
    zen = pairs(HERE / "zen4-pattern31/samples.csv", "branch_misses")
    assert rv.keys() == zen.keys() and all(len(v) == 31 for v in zen.values())
    fig, axes = plt.subplots(1, 3, figsize=(12, 3.9), sharey=True)
    for n, ax in zip((1, 4, 16), axes):
        xs = sorted(length for sites, length in zen if sites == n)
        ys = [sorted(zen[n, x]) for x in xs]
        ax.fill_between(xs, [v[3] for v in ys], [v[27] for v in ys],
                        color="#e6b894", alpha=.65, label="Zen 4 P10–P90")
        ax.plot(xs, [statistics.median(v) for v in ys], "s-", ms=4, color="#ac542c",
                label="Zen 4 median (31)")
        ax.plot(xs, [rv[n,x][0] for x in xs], "o-", ms=4, color="#277390", label="kmhv3")
        ax.axhline(10, color="#888", ls=":", lw=1)
        ax.set(xscale="log", title=f"{n} static PC" + ("s" if n > 1 else ""),
               xlabel="Period per static PC")
        ax.set_xticks([8, 128, 1024, 8192], ["8", "128", "1K", "8K"])
        ax.grid(axis="y", alpha=.25)
    axes[0].set_ylabel("Shuffled − alternating misses / branch (%)")
    axes[0].legend(fontsize=9)
    fig.tight_layout()
    save(fig, HERE, "pattern-spread")


if __name__ == "__main__":
    main()
