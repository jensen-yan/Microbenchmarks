#!/usr/bin/env python3
"""Time paired branches on Zen or Apple Silicon with the existing native timer."""
import argparse
import json
import os
from pathlib import Path
import platform
import sys
import statistics
import subprocess
import tempfile
import time

from kernels import HERE, cases, prepare, rounds, write_csv


sys.path.insert(0, str(HERE.parent))
from quiet_cpu import measured


def cpu_ticks(cpu):
    for line in Path("/proc/stat").read_text().splitlines():
        words = line.split()
        if words[0] == f"cpu{cpu}":
            nums = list(map(int, words[1:9]))
            return sum(nums), sum(nums) - nums[3] - nums[4]
    raise ValueError(cpu)


def watch(cpus):
    return [cpu_ticks(i) for i in cpus]


def utilization(a, b):
    return [round(100*(y[1]-x[1])/max(1, y[0]-x[0]), 2) for x, y in zip(a, b)]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cpu", type=int)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--repeats", type=int, default=7)
    args = p.parse_args()
    mac = platform.system() == "Darwin"
    isa = {"arm64": "aarch64", "aarch64": "aarch64", "x86_64": "amd64"}[platform.machine()]
    if args.repeats < 3 or (not mac and args.cpu not in os.sched_getaffinity(0)):
        p.error("Need >=3 repeats and an allowed --cpu on Linux")
    args.out.mkdir(parents=True)
    cpus = []
    if not mac:
        siblings = Path(f"/sys/devices/system/cpu/cpu{args.cpu}/topology/thread_siblings_list")
        cpus = [args.cpu] + [int(i) for i in siblings.read_text().strip().split(",") if int(i) != args.cpu]
    opts = dict(host=platform.node(), machine=platform.machine(), platform=platform.platform(),
                cpu_and_siblings=cpus, timer="calibrated ns" if mac else "user PMU cycles",
                cc=subprocess.check_output(["cc", "--version"], text=True).splitlines()[0])
    if not mac:
        opts["model"] = next(l.split(":")[1].strip() for l in open("/proc/cpuinfo") if l.startswith("model name"))
    (args.out/"run.json").write_text(json.dumps(opts, indent=2)+"\n")
    selected = [c for c in cases() if not (c.name.startswith("cold") or (c.name.startswith("pairs-") and c.pairs > 64) or c.b == "change")]
    samples, occupancy = [], []
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for c in selected:
            path = root/c.name
            path.mkdir()
            warm, laps = rounds(c)
            prepare(path, c, isa, warm, laps)
            subprocess.run(["cc", "-O2", "-DTT_NATIVE", "-I", path, "-I", HERE.parent/"native",
                            HERE/"bench.c", path/"kernels.S", HERE.parent/"native/calibrate.S",
                            "-o", path/"run"], check=True)
        good = 0
        for attempt in range(args.repeats*6):
            if good == args.repeats:
                break
            if cpus:
                before = watch(cpus)
                time.sleep(1)
                start = watch(cpus)
                idle = utilization(before, start)
                record = dict(attempt=attempt, epoch=int(time.time()), pre_busy_pct=idle[0],
                              pre_sibling_pct=max(idle[1:], default=0))
                if max(idle) > 2:
                    occupancy.append(dict(record, accepted=0))
                    continue
                occupancy.append(dict(record, accepted=1))
            batch = []
            for c in selected:
                cmd = [root/c.name/"run"]
                if cpus:
                    cmd = ["taskset", "-c", str(args.cpu), *cmd]
                    output = measured(cmd, args.cpu, args.out/"cpu-during.csv", c.name, good+1)
                else:
                    output = subprocess.check_output(cmd, text=True)
                lines = output.splitlines()
                clock = next((l.split(",")[1:] for l in lines if l.startswith("CLOCK,")), ["", "", ""])
                _, _, cycles, check, ns, misses, freq1, freq2 = next(l for l in lines if l.startswith("ROW,")).split(",")
                warm, laps = rounds(c)
                ops = 2 * c.pairs * laps
                batch.append(dict(case=c.name, attempt=attempt, warm=warm, laps=laps, operations=ops,
                                  cycles=int(cycles), cycles_per_branch=int(cycles)/ops, checksum=check,
                                  ns=ns, clock_ns=clock[0], clock_cycles=clock[1], clock_tsc=clock[2], branch_misses=misses, ghz_before=freq1, ghz_after=freq2))
            samples.extend(dict(row, accepted=1) for row in batch)
            good += 1
    if occupancy:
        write_csv(args.out/"cpu-idle.csv", occupancy)
    if good != args.repeats:
        if samples:
            write_csv(args.out/"samples.csv", samples)
        raise RuntimeError("Insufficient quiet passes")
    if mac:
        f = sorted(float(r[k]) for r in samples for k in ("ghz_before","ghz_after"))
        floor = 0.9*f[int(.95*(len(f)-1))]
        for r in samples:
            lo, hi = sorted(map(float, (r["ghz_before"], r["ghz_after"])))
            r["accepted"] = int(lo >= floor and hi <= 1.05*lo)
    write_csv(args.out/"samples.csv", samples)
    summary = []
    for c in selected:
        group = [r for r in samples if r["case"] == c.name and r["accepted"]]
        if len(group) <= args.repeats//2:
            raise RuntimeError(f"Insufficient valid cycles at {c.name}")
        row = sorted(group, key=lambda r: r["cycles"])[(len(group)-1)//2]
        med = row["cycles_per_branch"]
        summary.append(dict(row, valid=len(group), mad=statistics.median(abs(r["cycles_per_branch"]-med) for r in group)))
    write_csv(args.out/"measurements.csv", summary)


if __name__ == "__main__":
    main()
