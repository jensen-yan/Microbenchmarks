#!/usr/bin/env python3
"""Build selected AsmGen RV64 kernels, run kmhv3 and collect one row per ROI."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess

import indirect

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
FAMILIES = ("btb", "pattern", "ras", "indirect")
# Each guest defines its own warmup, stats boundaries and termination.
SIM_FLAGS = ("--raw-cpt", "--disable-difftest", "--warmup-insts-no-switch=0", "--maxinsts=0")
FIELDS = ("suite", "variant", "spacing", "sites", "length", "depth", "warm_iters",
          "iters", "operations", "cycles", "ones", "cond_misses", "return_misses",
          "cond_branches", "returns", "roi_cpu_cycles", "cycles_per_op")


def positive(value):
    if type(value) is not int or value < 1 or value > 0xffffffff:
        raise ValueError(f"Expected positive uint32, got {value!r}")
    return value


def points(values):
    if not values or len(set(values)) != len(values):
        raise ValueError(f"Empty or duplicate sweep: {values}")
    return [positive(v) for v in values]


def series(profile, selected):
    if "indirect" in selected:
        yield from indirect.jobs(profile["indirect"], points)
    if "btb" in selected:
        conf = profile["btb"]
        for kind in conf["types"]:
            if kind not in ("unconditional", "conditional"):
                raise ValueError(f"Unknown BTB branch type {kind}")
            for spacing in points(conf["spacing"]):
                yield f"btb-{kind}-{spacing}", kind, spacing, points(conf["counts"])
    if "ras" in selected:
        yield "ras", "ras", 0, points(profile["ras"]["depths"])
    if "pattern" in selected:
        for sites in points(profile["pattern"]["sites"]):
            yield f"pattern-{sites}", "pattern", 0, [sites]


def cases(profile, kind, spacing, counts):
    if kind in ("cyclic", "history"):
        return indirect.cases(profile, kind, spacing, counts, positive, points)
    rows, declarations, calls = [], [], []
    for n in counts:
        is_pattern = kind == "pattern"
        if is_pattern:
            symbol = f"branchhist{n}"
            declarations.append(f"extern uint64_t {symbol}(uint64_t, uint32_t **, uint32_t);")
        else:
            symbol = f"returnstack{n}" if kind == "ras" else f"btb{spacing}{kind.title()}{n}"
            declarations.append(f"extern void {symbol}(uint64_t);")

        lengths = points(profile["pattern"]["lengths"]) if is_pattern else [1]
        variants = profile["pattern"].get("variants", ["zero", "alternating", "shuffled"]) if is_pattern else [kind]
        if is_pattern and (not variants or len(set(variants)) != len(variants) or
                           set(variants) - {"zero", "alternating", "shuffled"}):
            raise ValueError(f"Invalid pattern variants: {variants}")
        for length in lengths:
            if is_pattern and length % 2:
                raise ValueError("Balanced pattern comparisons require even lengths")
            lap = n * length
            minimum = profile["pattern"].get("min_warm_laps", profile["min_warm_laps"]) if is_pattern else profile["min_warm_laps"]
            warm = positive(length * max(positive(minimum),
                                         math.ceil(positive(profile["warm_ops"]) / lap)))
            reps = positive(length * max(positive(profile["min_measure_laps"]),
                                         math.ceil(positive(profile["measure_ops"]) / lap)))
            for variant in variants:
                row_id = len(rows)
                if is_pattern:
                    seed = positive(profile["pattern"]["seed"])
                    calls.append(f"pattern({row_id}, {symbol}, {n}, {length}, {variant.upper()}, "
                                 f"{seed}u, {warm}u, {reps}u);")
                else:
                    calls.append(f"chain({row_id}, {symbol}, {warm}u, {reps}u);")
                suite = kind if kind in ("pattern", "ras") else "btb"
                rows.append(dict(suite=suite, variant=variant, spacing=spacing,
                                 sites=n if suite != "ras" else 0, length=length if is_pattern else 0,
                                 depth=n if suite == "ras" else 0, warm_iters=warm,
                                 iters=reps, operations=reps * n))

    if kind == "pattern":
        declarations += ["#define HAS_PATTERN", f"#define MAX_SITES {max(counts)}",
                         f"#define MAX_LENGTH {max(lengths)}"]
    else:
        declarations.append("#define HAS_CHAIN")
    return rows, declarations, calls


def logged(cmd, cwd, env, log):
    with log.open("w") as stream:
        result = subprocess.run(cmd, cwd=cwd, env=env, stdout=stream, stderr=subprocess.STDOUT)
    if result.returncode:
        raise RuntimeError(f"{cmd[0]} failed in {cwd}. See {log}\n" +
                           "\n".join(log.read_text(errors="replace").splitlines()[-14:]))


def build(job, profile, dll, root, env, case_builder=cases):
    name, kind, spacing, counts = job
    path = root / name
    path.mkdir()
    rows, declarations, calls = case_builder(profile, kind, spacing, counts)
    (path / "cases.h").write_text("\n".join(declarations) + "\n")
    (path / "run_cases.inc").write_text("static void run_cases(void)\n{\n    " +
                                        "\n    ".join(calls) + "\n}\n")
    if kind in ("cyclic", "history"):
        shutil.copy(HERE / "indirect.h", path)
    shutil.copy(HERE / "guest.c", path)
    shutil.copy(HERE / "pattern.h", path)
    logged(["dotnet", dll, "rv-kernels", "kernels.S", kind, str(spacing),
            ",".join(map(str, counts))], path, env, path / "asmgen.log")
    logged(["make", "-s", "-f", HERE / "Makefile", "ARCH=riscv64-xs",
            "LINUX_GNU_TOOLCHAIN=1", "MARCH=rv64gc", "image"], path, env, path / "make.log")
    return path, rows


def counters(stats, has_indirect=False):
    names = {"system.cpu.branchPred." + suffix: column for suffix, column in (
        ("condMiss", "cond_misses"), ("returnMiss", "return_misses"),
        ("condNum", "cond_branches"), ("returnNum", "returns"))}
    names["system.cpu.numCycles"] = "roi_cpu_cycles"
    if has_indirect:
        for stat, column in (("branchClassCounts", "indirect_jumps"), ("branchClassMisses", "indirect_misses")):
            names[f"system.cpu.branchPred.{stat}::indirect_jump"] = column
    blocks = []
    with stats.open() as stream:
        for line in stream:
            if "Begin Simulation Statistics" in line:
                values = {}
            elif line.startswith(("system.cpu.branchPred.", "system.cpu.numCycles ")):
                name, value, *_ = line.split()
                if name in names:
                    values[names[name]] = int(value)
            elif "End Simulation Statistics" in line:
                if values.keys() != set(names.values()):
                    raise ValueError(f"Missing branch stats in {stats}: {values}")
                blocks.append(values)
    return blocks


def simulate(prepared, args, env):
    path, rows = prepared
    m5out = path / "m5out"
    image = path / "build/frontend-riscv64-xs.bin"
    log = path / "gem5.log"
    cmd = [args.binary, "--outdir", m5out, "--listener-mode=off",
           args.gem5 / "configs/example/kmhv3.py", *SIM_FLAGS, f"--generic-rv-cpt={image}"]
    logged(cmd, args.gem5, env, log)
    output = log.read_text(errors="replace")
    records = re.findall(r"^CNC_ROW (\d+) (\d+) (\d+)$", output, re.M)
    if len(records) != len(rows) or not re.search(r"^CNC_DONE$", output, re.M):
        raise ValueError(f"Incomplete guest output in {log} ({len(records)}/{len(rows)} rows)")
    has_indirect = rows[0]["suite"] == "indirect"
    checks = re.findall(r"^CNC_IND (\d+) (\d+) (\d+) (\d+) (\d+)$", output, re.M)
    if len(checks) != (len(rows) if has_indirect else 0):
        raise ValueError(f"Incomplete indirect landing checks in {log}")
    blocks = counters(m5out / "stats.txt", has_indirect)
    if len(blocks) != len(rows) + 1:  # one explicit dump per ROI plus simulator exit
        raise ValueError(f"Unexpected stats count in {m5out}: {len(blocks)}")
    for i, (row, record, stats) in enumerate(zip(rows, records, blocks)):
        row_id, elapsed, ones = map(int, record)
        if row_id != i or elapsed <= 0:
            raise ValueError(f"Invalid measurement in {log}: {record}")
        if has_indirect:
            if int(checks[i][0]) != i or stats["indirect_jumps"] != row["operations"]:
                raise ValueError(f"Indirect branch count mismatch at {path.name}/{i}: {stats}")
            row.update(indirect.check_record(row, checks[i][1:]))
        if row["suite"] == "btb":
            # Both loops have one conditional back-edge or exit per lap.
            expected = row["operations"] if row["variant"] == "conditional" else row["iters"]
            if stats["cond_branches"] != expected:
                raise ValueError(f"BTB conditional branch count mismatch at {path.name}/{i}: {stats}")
        if row["suite"] == "pattern" and stats["cond_branches"] != row["operations"] + row["iters"]:
            raise ValueError(f"Pattern branch count mismatch at {path.name}/{i}: {stats}")
        if row["suite"] == "ras" and stats["returns"] != row["operations"] + 1:
            raise ValueError(f"RAS return count mismatch at {path.name}/{i}: {stats}")
        row.update(cycles=elapsed, ones=ones, **stats,
                   cycles_per_op=f"{elapsed / row['operations']:.6f}")
    print(f"{path.name}: {len(rows)} measured intervals", flush=True)
    return rows


def revision(path):
    return subprocess.check_output(["git", "-C", path, "rev-parse", "HEAD"], text=True).strip()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--profile", type=Path, default=HERE / "round4.json")
    p.add_argument("--gem5", type=Path, default=REPO.parent / "gem5")
    p.add_argument("--am", type=Path, default=REPO.parent / "nexus-am")
    p.add_argument("--binary", type=Path, help="default: GEM5/build/RISCV/gem5.fast")
    p.add_argument("--only", nargs="+", choices=FAMILIES)
    p.add_argument("--jobs", type=int, default=1, help="concurrent simulators")
    p.add_argument("--out", type=Path, required=True, help="new directory for this run")
    args = p.parse_args()
    args.gem5, args.am, args.out = (x.resolve() for x in (args.gem5, args.am, args.out))
    args.binary = (args.binary or args.gem5 / "build/RISCV/gem5.fast").resolve(strict=True)
    positive(args.jobs)
    profile = json.loads(args.profile.read_text())
    args.only = args.only or [k for k in FAMILIES if k in profile]
    jobs = list(series(profile, args.only))
    if not jobs or len({j[0] for j in jobs}) != len(jobs):
        p.error("The profile must select at least one series and give each series a unique name")
    root = args.out
    root.mkdir(parents=True)
    env = dict(os.environ, AM_HOME=str(args.am), GEM5_HOME=str(args.gem5),
               GEM5_INCLUDE=str(args.gem5 / "include"), PYTHONDONTWRITEBYTECODE="1",
               DOTNET_CLI_HOME=str(root / ".dotnet"), DOTNET_CLI_TELEMETRY_OPTOUT="1")
    (root / "profile.json").write_text(json.dumps(profile, indent=2) + "\n")
    metadata = dict(gem5=revision(args.gem5), nexus_am=revision(args.am),
                    microbenchmarks=revision(REPO), selected=args.only,
                    binary=args.binary.name, binary_sha256=hashlib.sha256(args.binary.read_bytes()).hexdigest(),
                    config=" ".join(("configs/example/kmhv3.py", *SIM_FLAGS, "--generic-rv-cpt=<image>")))
    (root / "run.json").write_text(json.dumps(metadata, indent=2) + "\n")
    # Build serially: nexus-am make writes common AM/klib archives.
    target = root / "generator"
    logged(["dotnet", "build", REPO / "AsmGen", "-c", "Release", "-o", target,
            "-p:NuGetAudit=false"], root, env, root / "dotnet.log")
    prepared = [build(job, profile, target / "AsmGen.dll", root, env) for job in jobs]
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        results = list(pool.map(lambda job: simulate(job, args, env), prepared))
    with (root / "measurements.csv").open("w", newline="") as stream:
        fields = FIELDS
        if "indirect" in args.only:
            fields += ("targets", *indirect.CHECK_FIELDS, "indirect_jumps", "indirect_misses")
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for rows in results:
            writer.writerows(rows)


if __name__ == "__main__":
    main()
