#!/usr/bin/env python3
"""Overlay measured frontend costs from matching kmhv3 and native result directories."""
import argparse
import csv
import json
import math
from pathlib import Path
from typing import NamedTuple, Optional

from plot import COLORS, MIN_EXCESS_MISS_RATE, plt, save, scale


class Point(NamedTuple):
    suite: str
    variant: str
    spacing: int
    sites: int
    length: int
    depth: int
    targets: int = 0


class Measurement(NamedTuple):
    cycles: int
    misses: Optional[int]
    operations: int
    warm_iters: int
    iters: int
    ones: int
    period_hash: Optional[int] = None

    @property
    def cost(self):
        return self.cycles / self.operations


LABELS = {"kmhv3": "XS GEM5 kmhv3", "zen4": "Zen 4", "m4": "M4 (calibrated)"}
MARKERS = ("o", "s", "^", "D", "v")


def load(directory):
    data = {}
    with (directory / "measurements.csv").open() as f:
        for r in csv.DictReader(f):
            key = Point(r["suite"], r["variant"], int(r["spacing"]), int(r["sites"]),
                        int(r["length"]), int(r["depth"]), int(r.get("targets") or 0))
            if key in data:
                raise ValueError(f"Duplicate point {key} in {directory}")
            miss_column = "indirect_misses" if key.suite == "indirect" else "cond_misses"
            misses = r.get(miss_column, r.get("branch_misses"))
            data[key] = Measurement(int(r["cycles"]), int(misses) if misses else None,
                                    int(r["operations"]), int(r["warm_iters"]),
                                    int(r["iters"]), int(r["ones"]),
                                    int(r["period_hash"]) if key.suite == "indirect" else None)
    if not data:
        raise ValueError(f"Empty input: {directory}")
    return data


def graph(title, rows, columns, note=None):
    fig, grid = plt.subplots(rows, columns, squeeze=False,
                             figsize=(max(6.9, 3.9 * columns), 1.25 + 2.85 * rows))
    fig.suptitle(title, fontsize=15, fontweight="bold", y=.98)
    fig.subplots_adjust(top=1 - .95 / fig.get_figheight(),
                        bottom=(.85 if note else .58) / fig.get_figheight(),
                        left=.09, right=.98, hspace=.55, wspace=.31)
    if note:
        fig.text(.09, .025, note, fontsize=8.8, color="#404952")
    for ax in grid.flat:
        ax.grid(axis="y", color="#d9dee3", linewidth=.7)
        ax.set_axisbelow(True)
    return fig, grid


def draw(ax, x, y, index, label):
    ax.plot(x, y, color=COLORS[index % len(COLORS)], marker=MARKERS[index % len(MARKERS)],
            markersize=4, markerfacecolor="white", linewidth=1.65, label=label)


def sweep_axis(ax, xs):
    # A single qualified recovery point must retain the full sweep's horizontal axis.
    ax.set_xlim(min(xs) / 1.17, max(xs) * 1.17)
    if len(xs) > 6:
        low, high = math.log2(min(xs)), math.log2(max(xs))
        targets = [low + i * (high - low) / 5 for i in range(6)]
        ticks = {min(xs, key=lambda x: abs(math.log2(x) - t)) for t in targets}
        ax.set_xticks(sorted(ticks))
    else:
        ax.set_xticks(xs)


def match_cost_axes(axes):
    ymax = max(ax.get_ylim()[1] for ax in axes)
    ymin = min(0, min(ax.dataLim.ymin for ax in axes))
    for ax in axes:
        ax.set_ylim(ymin * 1.05, ymax)


def finish(fig, grid, out, name):
    handles, labels = grid.flat[0].get_legend_handles_labels()
    fig.legend(handles, labels, ncol=len(labels), loc="upper center",
               bbox_to_anchor=(.5, 1 - .34 / fig.get_figheight()), frameon=False)
    save(fig, out, name)


def btb(sets, out):
    keys = list(sets[0][1])
    spacings = sorted({k.spacing for k in keys if k.suite == "btb"})
    kinds = [v for v in ("unconditional", "conditional") if any(k.variant == v for k in keys)]
    if not kinds:
        return
    fig, grid = graph("Taken branches  |  throughput and footprint", len(kinds), len(spacings),
                      "kmhv3, 4 B conditional chain: multiple taken branches in one fetch block interfere.\n"
                      "AArch64 at 4 B branches to the next instruction address.")
    for row, kind in enumerate(kinds):
        for col, stride in enumerate(spacings):
            ax = grid[row, col]
            points = sorted(k for k in keys if k.suite == "btb" and k.variant == kind and k.spacing == stride)
            for i, (label, data) in enumerate(sets):
                draw(ax, [k.sites for k in points], [data[k].cost for k in points], i, label)
            ax.set_title(f"{kind.capitalize()} · {stride} B")
            ax.set_ylim(bottom=0)
            scale(ax, "Static branch sites", "Cycles / branch site", True)
            sweep_axis(ax, [k.sites for k in points])
        match_cost_axes(grid[row])
    finish(fig, grid, out, "btb")


def patterns(sets, out):
    keys = list(sets[0][1])
    sites = sorted({k.sites for k in keys if k.suite == "pattern"})
    if not sites:
        return
    pat, pg = graph("Direction prediction  |  repeated shuffled pattern", 1, len(sites))
    rec, rg = graph("Misprediction recovery  |  shuffled minus alternating", 2, len(sites),
                    "Bottom: ≥10% extra misses per tested branch. kmhv3 counts conditional misses; "
                    "Linux PMU counts retired branch misses.\n"
                    "A time-only run contributes to the top row.")
    pairs = []
    for col, n in enumerate(sites):
        points = sorted(k for k in keys if k.suite == "pattern" and k.variant == "shuffled" and k.sites == n)
        xs = [k.length for k in points]
        for i, (label, data) in enumerate(sets):
            cost, excess, penalty = [], [], []
            for k in points:
                shuffled = data[k]
                alt = data[k._replace(variant="alternating")]
                if shuffled[2:] != alt[2:]:
                    raise ValueError(f"Unmatched pattern controls for {label} at {k}")
                ops = shuffled.operations
                dc = shuffled.cycles - alt.cycles
                dm = None
                if shuffled.misses is not None and alt.misses is not None:
                    dm = shuffled.misses - alt.misses
                qualified = dm is not None and dm / ops >= MIN_EXCESS_MISS_RATE
                per_miss = dc / dm if qualified else None
                cost.append(shuffled.cost)
                excess.append(dc / ops)
                penalty.append(per_miss if qualified else float("nan"))
                pairs.append(dict(machine=label, sites=n, length=k.length, operations=ops,
                                  delta_cycles=dc, delta_misses=dm, extra_cycles_per_branch=dc / ops,
                                  extra_cycles_per_miss=per_miss))
            for ax, curve in ((pg[0, col], cost), (rg[0, col], excess), (rg[1, col], penalty)):
                draw(ax, xs, curve, i, label)
        for ax, ylabel in ((pg[0, col], "Cycles / tested branch"),
                           (rg[0, col], "Extra cycles / tested branch"),
                           (rg[1, col], "Extra cycles / extra miss")):
            ax.set_title(f"{n} static " + ("PC" if n == 1 else "PCs"))
            scale(ax, "Pattern length per PC (outcomes)", ylabel, True)
            sweep_axis(ax, xs)
    for grid in (pg, rg):
        for row in grid:
            match_cost_axes(row)
    finish(pat, pg, out, "pattern")
    finish(rec, rg, out, "recovery")
    with (out / "recovery.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=pairs[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(pairs)


def ras(sets, out):
    points = sorted(k for k in sets[0][1] if k.suite == "ras")
    if not points:
        return
    fig, grid = graph("Return address stack", 1, 1)
    ax = grid[0, 0]
    for i, (label, data) in enumerate(sets):
        draw(ax, [k.depth for k in points], [data[k].cost for k in points], i, label)
    scale(ax, "Nested call depth", "Cycles / call + return pair")
    ax.set_ylim(bottom=0)
    finish(fig, grid, out, "ras")


def indirect_plots(sets, out):
    for kind, axis, xlabel, title in (
        ("cyclic", "sites", "Static indirect branch sites", "Indirect jumps | cyclic targets"),
        ("history", "length", "Repeated sequence length", "Indirect jumps | shuffled targets at one site"),
    ):
        keys = [k for k in sets[0][1] if k.suite == "indirect" and k.variant == kind]
        targets = sorted({k.targets for k in keys})
        if not targets:
            continue
        cols = min(3, len(targets))
        rows = (len(targets) + cols - 1) // cols
        fig, grid = graph(title, rows, cols)
        for ax, n in zip(grid.flat, targets):
            points = sorted((k for k in keys if k.targets == n), key=lambda k: getattr(k, axis))
            xs = [getattr(k, axis) for k in points]
            for i, (label, data) in enumerate(sets):
                draw(ax, xs, [data[k].cost for k in points], i, label)
            ax.set_title(f"{n} target" + ("s" if n > 1 else "") + " per site")
            scale(ax, xlabel, "Cycles / indirect jump", True)
            sweep_axis(ax, xs)
            ax.set_ylim(bottom=0)
        axes = list(grid.flat)
        match_cost_axes(axes[:len(targets)])
        for ax in axes[len(targets):]:
            ax.set_visible(False)
        finish(fig, grid, out, "indirect-" + kind)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directories", nargs="+", type=Path, help="one result directory per machine")
    p.add_argument("--out", required=True, type=Path)
    args = p.parse_args()
    sets, seeds = [], set()
    for d in args.directories:
        data = load(d)
        label = LABELS.get(d.name, d.name)
        meta = json.loads((d / "run.json").read_text())
        if any(k.suite == "pattern" for k in data):
            if "profile" in meta:
                seeds.add(meta["profile"]["pattern"]["seed"])
            elif (d / "profile.json").exists():
                seeds.add(json.loads((d / "profile.json").read_text())["pattern"]["seed"])
            elif d.resolve() == Path(__file__).resolve().parent / "results/kmhv3":
                seeds.add(124871)  # seed recorded in the archived round-one README
        if sets:
            ref = sets[0][1]
            if data.keys() != ref.keys() or any(v[2:] != ref[k][2:] for k, v in data.items()):
                p.error(f"Different sweep points, training budgets, or checksums in {d}")
        sets.append((label, data))
    if len(seeds) > 1:
        p.error("Pattern input seeds differ")
    args.out.mkdir(parents=True, exist_ok=True)
    btb(sets, args.out)
    patterns(sets, args.out)
    ras(sets, args.out)
    indirect_plots(sets, args.out)


if __name__ == "__main__":
    main()
