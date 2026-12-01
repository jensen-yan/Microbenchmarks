#!/usr/bin/env python3
"""Draw frontend cost curves from run.py's measured intervals."""
import argparse
import csv
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter, PercentFormatter

COLORS = ("#2869a6", "#db6b28", "#298354", "#8457a9", "#ad3e52")
MIN_EXCESS_MISS_RATE = 0.10
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10,
                     "axes.spines.top": False, "axes.spines.right": False,
                     "svg.fonttype": "none", "svg.hashsalt": "cnc-xs"})


def load(path):
    with path.open() as stream:
        return [{k: (v if k in ("suite", "variant") else float(v) if k == "cycles_per_op" else int(v))
                 for k, v in row.items()} for row in csv.DictReader(stream)]


def axes(title, count=1):
    fig, grid = plt.subplots(1, count, figsize=(5.7 * count, 4.05), squeeze=False,
                             layout="constrained")
    fig.suptitle("XS GEM5 kmhv3  |  " + title, fontweight="bold")
    for ax in grid[0]:
        ax.grid(axis="y", color="#d9dee3", linewidth=.7)
        ax.set_axisbelow(True)
        ax.spines[["bottom", "left"]].set_color("#a6afb7")
    return fig, grid[0]


def line(ax, xy, index, label):
    xy = sorted(xy)
    if xy:
        ax.plot(*zip(*xy), color=COLORS[index % len(COLORS)], marker="o",
                markersize=3.4, linewidth=1.7, label=label)


def scale(ax, xlabel, ylabel, log=False):
    ax.set(xlabel=xlabel, ylabel=ylabel)
    if log:
        ax.set_xscale("log", base=2)
        ax.xaxis.set_major_formatter(FuncFormatter(
            lambda x, _: f"{x / 1024:g}k" if x >= 1024 else f"{x:g}"))


def save(fig, out, name):
    path = out / (name + ".svg")
    fig.savefig(path, metadata={"Date": None})
    plt.close(fig)
    # Matplotlib appends a space before newlines in SVG path coordinates.
    path.write_bytes(path.read_bytes().replace(b" \n", b"\n"))


def btb(rows, out):
    kinds = list(dict.fromkeys(r["variant"] for r in rows))
    fig, panels = axes("Taken branch throughput and footprint", len(kinds))
    for ax, kind in zip(panels, kinds):
        group = [r for r in rows if r["variant"] == kind]
        for i, spacing in enumerate(sorted({r["spacing"] for r in group})):
            line(ax, [(r["sites"], r["cycles_per_op"]) for r in group
                      if r["spacing"] == spacing], i, f"{spacing} B")
        ax.set_title(kind.capitalize())
        scale(ax, "Static branch sites in chain", "Cycles / branch site", True)
        ax.set_ylim(bottom=0)
        ax.legend(title="PC spacing")
    if len(panels) > 1:
        ymax = max(ax.get_ylim()[1] for ax in panels)
        for ax in panels:
            ax.set_ylim(0, ymax)
    save(fig, out, "btb")


def pattern(rows, out):
    by_point = defaultdict(dict)
    for row in rows:
        key = (row["sites"], row["length"])
        if row["variant"] in by_point[key]:
            raise ValueError(f"Duplicate pattern input at {key}")
        by_point[key][row["variant"]] = row
    results = []
    for (sites, length), modes in sorted(by_point.items()):
        zero, alt, rnd = (modes[k] for k in ("zero", "alternating", "shuffled"))
        ops = rnd["operations"]
        if not ops == alt["operations"] == zero["operations"] or rnd["ones"] != alt["ones"]:
            raise ValueError(f"Unmatched controls for {sites} PCs x {length} outcomes")
        dc = rnd["cycles"] - alt["cycles"]
        dm = rnd["cond_misses"] - alt["cond_misses"]
        results.append(dict(sites=sites, length=length, operations=ops,
                            excess_vs_zero=(rnd["cycles"] - zero["cycles"]) / ops,
                            delta_cycles=dc, delta_cond_misses=dm,
                            delta_cycles_per_branch=dc / ops, delta_miss_rate=dm / ops,
                            cycles_per_extra_miss=dc / dm if dm / ops >= MIN_EXCESS_MISS_RATE else None))
    with (out / "pattern-pairs.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=results[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)
    fig, (cost, excess) = axes("Direction pattern capacity", 2)
    recovery, (miss, penalty) = axes("Conditional misprediction recovery", 2)
    for i, sites in enumerate(sorted({r["sites"] for r in rows})):
        label = f"{sites} static PC" + ("s" if sites > 1 else "")
        group = [r for r in results if r["sites"] == sites]
        line(cost, [(r["length"], r["cycles_per_op"]) for r in rows
                    if r["sites"] == sites and r["variant"] == "shuffled"], i, label)
        for ax, metric in ((excess, "excess_vs_zero"), (miss, "delta_miss_rate"),
                           (penalty, "cycles_per_extra_miss")):
            # NaNs break a curve at weakly identified points.
            points = [(r["length"], r[metric] if r[metric] is not None else float("nan"))
                      for r in group]
            line(ax, points, i, label)
    for ax, title, ylabel in (
        (cost, "Repeated shuffled pattern", "Cycles / tested branch"),
        (excess, "Shuffled minus all-zero input", "Extra cycles / tested branch"),
        (miss, "Shuffled minus alternating input", "Extra conditional misses / tested branch"),
        (penalty, "Points with ≥10% extra misses", "Extra cycles / extra conditional miss")):
        ax.set_title(title)
        scale(ax, "Pattern length per PC (outcomes)", ylabel, True)
        ax.legend()
    cost.set_ylim(bottom=0)
    excess.axhline(0, color="#888888", linewidth=.7)
    miss.yaxis.set_major_formatter(PercentFormatter(1))
    save(fig, out, "pattern")
    save(recovery, out, "recovery")


def ras(rows, out):
    fig, (cost, miss) = axes("Return address stack", 2)
    line(cost, [(r["depth"], r["cycles_per_op"]) for r in rows], 0, "Call + return")
    line(miss, [(r["depth"], r["return_misses"] / r["returns"]) for r in rows], 1, "Return misses")
    for ax, ylabel in ((cost, "Cycles / call + return pair"), (miss, "Mispredicted returns")):
        scale(ax, "Nested call depth", ylabel)
        ax.set_ylim(bottom=0)
    miss.yaxis.set_major_formatter(PercentFormatter(1))
    save(fig, out, "ras")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    groups = defaultdict(list)
    for row in load(args.csv):
        groups[row["suite"]].append(row)
    args.out.mkdir(parents=True, exist_ok=True)
    for suite, rows in groups.items():
        {"btb": btb, "pattern": pattern, "ras": ras}[suite](rows, args.out)


if __name__ == "__main__":
    main()
