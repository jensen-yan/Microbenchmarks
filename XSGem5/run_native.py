#!/usr/bin/env python3
"""Run AsmGen frontend kernels on one Linux CPU or a macOS performance-class thread."""
import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

import indirect
from run import HERE, REPO, FAMILIES, cases, series

ASM = REPO / "AsmGen/DataFiles"
NATIVE = HERE / "native"


def assembly(arch, kind, spacing, counts, darwin):
    if kind in ("cyclic", "history"):
        lines = [".text", f'#include "indirect-{arch}.inc"']
        for sites in counts:
            symbol = ("_" if darwin else "") + f"indirect{sites}x{spacing}"
            lines.append(f"cnc_indirect {symbol}, {sites}, {spacing}")
        if not darwin:
            lines.append('.section .note.GNU-stack,"",%progbits')
        return "\n".join(lines) + "\n"
    lines = [".text", f'#include "frontend-{arch}.inc"']
    if not darwin:
        lines.append('.file "kernels.S"')
    for n in counts:
        if kind == "ras":
            name = f"returnstack{n}"
        elif kind == "pattern":
            name = f"branchhist{n}"
        else:
            if spacing < 4 or spacing > 128 or spacing % 4:
                raise ValueError("Native BTB spacing must be 4..128 B in steps of 4 B")
            name = f"btb{spacing}{kind.title()}{n}"
        sym = "_" + name if darwin else name
        lines.append(".globl " + sym)
        if kind == "pattern":
            lines.append(f"cnc_pattern {sym}, {n}")
        elif kind == "ras":
            lines.append(f"cnc_ras_outer {sym}, {name}_0")
            for i in range(n):
                child = f", {name}_{i+1}" if i+1 < n else ""
                lines.append(f"cnc_ras_callee {name}_{i}{child}")
        else:
            lines.append(f"cnc_btb {sym}, {n}, {spacing}, {int(kind == 'conditional')}")
    if not darwin:
        lines.append('.section .note.GNU-stack,"",%progbits')
    return "\n".join(lines) + "\n"


def write_csv(path, rows):
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, list(dict.fromkeys(k for row in rows for k in row)), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def collect(stdout, rows, repeat):
    samples, clocks = [], []
    checks = {}
    for record in csv.reader(stdout.splitlines()):
        if record[0].startswith("CNC_IND "):
            _, idx, *values = record[0].split()
            i = int(idx)
            if i in checks or not 0 <= i < len(rows) or rows[i]["suite"] != "indirect":
                raise ValueError(f"Unexpected indirect check: {record}")
            checks[i] = indirect.check_record(rows[i], values)
            continue
        if record[0] == "CLOCK":
            ns, cycles, ticks = map(int, record[1:])
            clocks.append(dict(repeat=repeat, ns=ns, pmu_cycles=cycles, tsc_ticks=ticks))
            continue
        tag, idx, cycles, ones, ns, misses, before, after = record
        if tag != "ROW" or int(idx) != len(samples) or min(int(cycles), int(ns)) <= 0:
            raise ValueError(f"Invalid timing record: {record}")
        row = rows[len(samples)]
        ops = row["operations"]
        if int(ones) != (ops // 2 if row["variant"] in ("shuffled", "alternating") else 0):
            raise ValueError(f"Pattern checksum mismatch: {record}")
        samples.append(dict(**row, repeat=repeat, cycles=int(cycles), ones=int(ones),
                            elapsed_ns=int(ns), branch_misses=misses, ghz_before=before,
                            ghz_after=after, cycles_per_op=round(int(cycles) / ops, 8)))
    if len(samples) != len(rows):
        raise ValueError("Incomplete measurement output")
    for i, sample in enumerate(samples):
        if sample["suite"] == "indirect":
            sample.update(checks[i])
    return samples, clocks


def main(argv=None, case_builder=cases):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", required=True, type=Path, help="new results directory")
    p.add_argument("--profile", default=HERE / "round4.json", type=Path)
    p.add_argument("--only", choices=FAMILIES, nargs="+")
    p.add_argument("--repeats", type=int, default=7, help="independent process runs per series")
    p.add_argument("--cpu", type=int, help="Linux logical CPU (required on Linux)")
    p.add_argument("--quiet-log", type=Path, help="Linux: log per-process core load and retry busy samples")
    p.add_argument("--cc", default=os.getenv("CC", "cc"))
    args = p.parse_args(argv)
    darwin = sys.platform == "darwin"
    arch = {"x86_64": "amd64", "aarch64": "aarch64", "arm64": "aarch64"}.get(platform.machine())
    if not arch or not (sys.platform == "linux" or (darwin and arch == "aarch64")):
        p.error("Use Linux x86-64/AArch64 or native arm64 Python on Apple silicon")
    if args.repeats < 1 or args.repeats % 2 != 1:
        p.error("Choose a positive odd repeat count for the median")
    if args.quiet_log and (darwin or args.quiet_log.exists()):
        p.error("--quiet-log requires Linux and a new log file")
    if darwin and args.cpu is not None:
        p.error("--cpu requires Linux affinity support")
    if not darwin and args.cpu not in os.sched_getaffinity(0):
        p.error("Select an allowed logical CPU with --cpu")
    if args.out.exists():
        p.error(f"Output directory already exists: {args.out}")
    profile = json.loads(args.profile.read_text())
    args.only = args.only or [k for k in FAMILIES if k in profile]
    jobs = list(series(profile, args.only))
    if not jobs or len({job[0] for job in jobs}) != len(jobs):
        p.error("Select a nonempty profile with distinct series")
    if darwin:
        brand = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True)
        model = brand.stdout.strip() or platform.machine()
    else:
        model = next((l.split(":", 1)[1].strip() for l in Path("/proc/cpuinfo").read_text().splitlines()
                      if l.startswith("model name")), platform.machine())
    metadata = dict(started_utc=datetime.now(timezone.utc).isoformat(), host=platform.node(), model=model, os=platform.platform(), arch=arch,
                    cpu=args.cpu, placement="interactive QoS" if darwin else "sched_setaffinity",
                    timer="monotonic_raw_ns * calibrated GHz" if darwin else "perf user CPU cycles",
                    misses=None if darwin else "perf user branch-misses (all retired branches)",
                    compiler=subprocess.check_output([args.cc, "--version"], text=True).splitlines()[0],
                    repeats=args.repeats, selected=args.only, profile=profile, binaries={})
    if not darwin:
        topology = Path(f"/sys/devices/system/cpu/cpu{args.cpu}/topology/thread_siblings_list")
        if topology.exists():
            metadata["smt_siblings"] = topology.read_text().strip()

    sources = [Path(__file__).resolve(), HERE / "run.py", HERE / "pattern.h",
               NATIVE / "main.c", NATIVE / "timing.h", NATIVE / "calibrate.S",
               ASM / f"frontend-{arch}.inc"]
    if "indirect" in args.only:
        sources += [HERE / "indirect.py", HERE / "indirect.h", ASM / f"indirect-{arch}.inc"]
    metadata["source_sha256"] = {str(p.relative_to(REPO)): hashlib.sha256(p.read_bytes()).hexdigest()
                                 for p in sources}
    raw, groups, clocks = [], [], []
    with tempfile.TemporaryDirectory(prefix="cnc-frontend-") as tmp:
        root = Path(tmp)
        for name, kind, spacing, counts in jobs:
            rows, decl, calls = case_builder(profile, kind, spacing, counts)
            (root / "cases.h").write_text("\n".join(decl) + "\n")
            (root / "run_cases.inc").write_text("static void run_cases(void) {\n" +
                                                "\n".join(calls) + "\n}\n")
            src = root / "kernels.S"
            src.write_text(assembly(arch, kind, spacing, counts, darwin))
            exe = root / "bench"
            cc = [args.cc, "-O2", "-std=gnu11", "-Wall", "-Wextra", "-I", root, "-I", HERE,
                  "-I", ASM, NATIVE / "main.c", src, NATIVE / "calibrate.S", "-o", exe]
            if not darwin:
                cc.append("-no-pie")
            subprocess.run(cc, check=True)
            metadata["binaries"][name] = hashlib.sha256(exe.read_bytes()).hexdigest()
            cmd = [exe] if darwin else ["taskset", "-c", str(args.cpu), exe]
            runs = []
            for repeat in range(1, args.repeats + 1):
                if args.quiet_log:
                    from quiet_cpu import measured
                    stdout = measured(cmd, args.cpu, args.quiet_log, name, repeat)
                else:
                    stdout = subprocess.check_output(cmd, text=True)
                samples, freq = collect(stdout, rows, repeat)
                raw.extend(samples)
                runs.append(samples)
                clocks.extend(dict(series=name, **r) for r in freq)
            groups.extend(zip(*runs))
            print(f"{name}: {len(rows)} points x {args.repeats}", flush=True)
    args.out.mkdir(parents=True)
    write_csv(args.out / "samples.csv", raw)
    if clocks:
        write_csv(args.out / "clock-check.csv", clocks)
    floor = 0
    if darwin:
        # QoS is a scheduling preference. Suppress unstable brackets and samples
        # well below the fast cluster observed during this run (DVFS/migration).
        rates = sorted(float(r[k]) for r in raw for k in ("ghz_before", "ghz_after"))
        floor = 0.9 * rates[int(0.95 * (len(rates) - 1))]
        metadata["calibration_floor_ghz"] = floor
    (args.out / "run.json").write_text(json.dumps(metadata, indent=2) + "\n")

    summaries = []
    for group in groups:
        accepted = []
        for row in group:
            if darwin:
                lo, hi = sorted(float(row[k]) for k in ("ghz_before", "ghz_after"))
                if lo < floor or hi > 1.05 * lo:
                    continue
            accepted.append(row)
        if len(accepted) <= args.repeats // 2:
            raise SystemExit(f"Unstable calibration at {group[0]['suite']}/{group[0]['variant']}"
                             f", sites={group[0]['sites']}, length={group[0]['length']},"
                             f" depth={group[0]['depth']}. Inspect samples.csv and retry at idle.")
        accepted.sort(key=lambda r: r["cycles"])
        point = dict(accepted[(len(accepted) - 1) // 2])
        center = statistics.median(r["cycles_per_op"] for r in accepted)
        mad = statistics.median(abs(r["cycles_per_op"] - center) for r in accepted)
        point.update(accepted=len(accepted), mad_cycles_per_op=round(mad, 8))
        summaries.append(point)
    write_csv(args.out / "measurements.csv", summaries)


if __name__ == "__main__":
    main()
