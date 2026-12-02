#!/usr/bin/env python3
"""Compare elapsed cycles with identical A+B denominators, and show attribution."""
import argparse
import csv
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from kernels import HERE


def load(path):
    with path.open() as stream:
        return list(csv.DictReader(stream))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--results", type=Path, default=HERE.parent/"results/two-taken")
    p.add_argument("--m4", type=Path, help="optional M4 native output directory")
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    root, out = args.results, args.out or args.results
    out.mkdir(exist_ok=True,parents=True)
    sim = {(r["mode"],r["case"]):r for r in load(root/"kmhv3.csv")}
    edges = {r["case"]:r for r in load(root/"edges.csv") if r["mode"]=="both"}
    hardware = {"Zen 4":load(root/"zen4/measurements.csv")}
    if args.m4:
        hardware["M4 (estimated)"] = load(args.m4/"measurements.csv")
    platforms = {k:{r["case"]:r for r in rows} for k,rows in hardware.items()}
    for machine, rows in platforms.items():
        for n, r in rows.items():
            ref = sim["both",n]
            for key in ("warm","laps","operations","checksum"):
                if int(ref[key]) != int(r[key]):
                    raise ValueError(f"{n}: incompatible {machine} {key}")

    fig, axes = plt.subplots(2,1,figsize=(11,7.5),layout="constrained")
    names = ["cond-cond","cond-jump","jump-cond","jump-jump","cond-ind","ind-cond",
             "cond-call","cond-ret","call-ret","pairs-64"]
    x = np.arange(len(names))
    series = [(mode, {n:sim[mode,n] for n in names}) for mode in ("off","pred","fetch","both")]
    series += list(platforms.items())
    for i,(title, rows) in enumerate(series):
        axes[0].plot(x + (i-(len(series)-1)/2)*.065,[float(rows[n]["cycles_per_branch"]) for n in names],
                     marker="o",ms=5,lw=.8,label=title)
    axes[0].axhline(.5,ls=":",color=".5",lw=.9)
    axes[0].set(ylabel="Cycles / test branch",title="Paired branches  |  16 static pairs, plus a 64-pair conditional chain")
    axes[0].legend(ncol=len(series),loc="upper left")
    axes[0].set_xticks(x,names)
    for i,(k,title) in enumerate([("ab_enqueued","Enqueued together"),("ab_crossed","Fetched across A to B"),
                                  ("ab_both","Both on this edge")]):
        axes[1].bar(x[:-1]+(i-1)*.24,[100*int(edges[n][k])/int(edges[n]["b_visits"]) for n in names[:-1]],
                    width=.23,label=title)
    axes[1].set(title="Committed A to B pairs  |  kmhv3 with both switches",ylabel="% of B visits",ylim=(0,116))
    axes[1].legend(ncol=3,loc="upper right")
    axes[1].set_xticks(x[:-1],names[:-1])
    for ax in axes:
        ax.tick_params(axis="x",labelrotation=25)
        ax.grid(axis="y",alpha=.2)
    fig.savefig(out/"types.png",dpi=150)
    plt.close(fig)

    fig,axes = plt.subplots(2,2,figsize=(11,7),layout="constrained")
    ax=axes[0,0]
    distances=[-96,-16,8,16,32,56,60,64,68,96]
    names=["back-96","back-16","gap-8","cond-cond",*[f"gap-{d}" for d in distances[4:]]]
    for k,label in [("ab_enqueued","Enqueued"),("ab_crossed","Crossed")]:
        ax.plot(distances,[100*int(edges[n][k])/int(edges[n]["b_visits"]) for n in names],"o-",label=label)
    ax.set(xlabel="B entry minus A entry (bytes)",ylabel="% of B visits",title="Committed edges, both enabled")
    ax.legend()
    ax=axes[0,1]
    sizes=[16,64,128,512,2048,4096]
    names=["cond-cond",*[f"pairs-{i}" for i in sizes[1:]]]
    for mode in ("off","pred","fetch","both"):
        ax.plot(sizes,[float(sim[mode,n]["cycles_per_branch"]) for n in names],"o-",label=mode)
    ax.set(xscale="log",xlabel="Static pairs (16 B + 16 B)",ylabel="Cycles / test branch",title="Footprint")
    ax.legend(ncol=2)
    ax=axes[1,0]
    names=["dir-ones","dir-alternate","dir-random"]
    for i,(m,rs) in enumerate([("kmhv3 both",{n:sim["both",n] for n in names}),*platforms.items()]):
        ax.bar(np.arange(3)+i*.23,[float(rs[n]["cycles_per_branch"]) for n in names],.22,label=m)
    ax.set_xticks(np.arange(3)+.12,["Always taken","Alternating","Shuffled"])
    ax.set(ylabel="Cycles / test branch",title="Second conditional, period 1024")
    ax.legend()
    ax=axes[1,1]
    for name in ("cold","stay","switch"):
        rs=[r for r in load(root/"laps.csv") if r["case"]==name and r["mode"]=="both"]
        # Windows of two laps expose alternating predictor pairing phases.
        ax.plot([int(r["lap"]) for r in rs[1::2]],
                [100*(int(a["ab_enqueued"])+int(b["ab_enqueued"]))/32 for a,b in zip(rs[::2],rs[1::2])],
                ".-",label=name)
    ax.set(xlabel="Lap (two-lap windows)",ylabel="A + B enqueued together (%)",title="Cold start and indirect-target change")
    ax.legend()
    for ax in axes.flat:
        ax.grid(axis="y",alpha=.2)
    fig.savefig(out/"range-accuracy.png",dpi=150)


if __name__ == "__main__":
    main()
