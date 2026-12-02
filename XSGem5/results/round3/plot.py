"""Regenerate the round 3 figures from their adjacent ROI CSVs."""
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter

HERE = Path(__file__).resolve().parent
plt.rcParams.update({"svg.fonttype": "none", "svg.hashsalt": "cnc-round3",
                     "axes.spines.right": False, "axes.spines.top": False})
STYLES = {
    "baseline": ("kmhv3", "#263c58", "o", "-"),
    "two_taken": ("PairTAGE + two-taken", "#bf5427", "s", "--"),
    "two_fetch_taken": ("PairTAGE + two-taken + two-fetch", "#007e79", "^", ":"),
    "ahead4x": ("AheadBTB 4096", "#007e79", "^", "--"),
    "no_ahead": ("AheadBTB off", "#bf5427", "s", ":"),
    "tage4x": ("4× TAGE sets", "#007e79", "^", "--"),
    "exact": ("Exact history tables", "#8f4694", "D", "-."),
    "ghr": ("Outcome history", "#637c16", "x", ":"),
    "no_sc": ("MGSC off", "#bf5427", "s", "--"),
}


def rows(filename):
    with (HERE / filename).open() as f:
        return list(csv.DictReader(f))


def line(ax, mode, points):
    label, color, marker, style = STYLES[mode]
    x, y = zip(*sorted(points))
    ax.plot(x, y, color=color, linestyle=style, label=label, marker=marker,
            markerfacecolor="none", markersize=4, linewidth=1.5)


def log_axis(ax, ticks):
    ax.set_xscale("log", base=2)
    ax.set_xticks(ticks)
    ax.xaxis.set_major_formatter(FuncFormatter(
        lambda x, _: f"{x / 1024:g}K" if x >= 1024 else f"{x:g}"))
    ax.grid(axis="y", alpha=.22)


def save(fig, name):
    path = HERE / name
    fig.savefig(path, bbox_inches="tight", metadata={"Date": None})
    path.write_text("\n".join(line.rstrip() for line in path.read_text().splitlines()) + "\n")
    plt.close(fig)


def plot_btb(data):
    fig, axes = plt.subplots(2, 3, figsize=(12, 6.8), sharex=True, sharey=True)
    for row, variant in enumerate(("unconditional", "conditional")):
        for col, spacing in enumerate((4, 16, 64)):
            ax = axes[row, col]
            selected = [r for r in data if r["variant"] == variant and int(r["spacing"]) == spacing]
            for mode in ("baseline", "two_taken", "two_fetch_taken"):
                line(ax, mode, [(int(r["sites"]), float(r["cycles_per_op"]))
                                for r in selected if r["mode"] == mode])
            layout_note = " · intra-block interference" if variant == "conditional" and spacing == 4 else ""
            ax.set_title(f"{variant.capitalize()} · {spacing} B{layout_note}", fontsize=11)
            ax.set_yscale("log", base=2)
            ax.set_yticks([.5, 1, 2, 4, 8, 16])
            ax.yaxis.set_major_formatter(FuncFormatter(lambda y, _: f"{y:g}"))
            log_axis(ax, [4, 16, 64, 256, 1024, 4096, 8192, 32768])
    fig.legend(*axes[0, 0].get_legend_handles_labels(), loc="upper center",
               ncol=3, frameon=False)
    fig.supxlabel("Static branch sites")
    fig.supylabel("Cycles / test branch")
    fig.tight_layout(rect=(.015, .02, 1, .92))
    save(fig, "btb-two-taken.svg")

    fig, ax = plt.subplots(figsize=(7.6, 3.8))
    selected = [r for r in data if r["variant"] == "conditional" and r["spacing"] == "16"
                and 16 <= int(r["sites"]) <= 2048]
    for mode in ("baseline", "ahead4x", "no_ahead"):
        line(ax, mode, [(int(r["sites"]), float(r["cycles_per_op"]))
                        for r in selected if r["mode"] == mode])
    ax.set(xlabel="Static branch sites · 16 B conditional chain", ylabel="Cycles / test branch")
    log_axis(ax, [16, 32, 64, 128, 192, 256, 512, 1024, 2048])
    ax.legend(frameon=False)
    fig.tight_layout()
    save(fig, "ahead-btb.svg")


def plot_pattern(data):
    fig, axes = plt.subplots(1, 3, figsize=(12, 4.3), sharey=True)
    for ax, n in zip(axes, (1, 4, 16)):
        for mode in ("baseline", "tage4x", "exact", "ghr", "no_sc"):
            rates = {(int(r["length"]), r["variant"]): int(r["cond_misses"]) / int(r["operations"])
                     for r in data if int(r["sites"]) == n and r["mode"] == mode}
            points = [(length, 100 * (rate - rates[length, "alternating"]))
                      for (length, variant), rate in rates.items() if variant == "shuffled"]
            line(ax, mode, points)
        ax.set_title(f"{n} static PC" if n == 1 else f"{n} static PCs")
        log_axis(ax, [8, 32, 128, 512, 2048, 8192])
        ax.axhline(10, lw=.8, color="#777777", alpha=.6)
    axes[0].set_ylabel("Excess misses per 100 test branches")
    fig.legend(*axes[0].get_legend_handles_labels(), loc="upper center", ncol=5, frameon=False)
    fig.supxlabel("Pattern length per PC · shuffled minus alternating")
    fig.tight_layout(rect=(0, .03, 1, .9))
    save(fig, "pattern-capacity.svg")


if __name__ == "__main__":
    plot_btb(rows("btb.csv"))
    plot_pattern(rows("pattern.csv"))
