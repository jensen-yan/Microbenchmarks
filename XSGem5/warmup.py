#!/usr/bin/env python3
"""Measure isolated shuffled patterns at exact warmup lengths with a fixed ROI."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import json
import os
from pathlib import Path
import struct

import run
import check_warmup
import run_native
from run_native import write_csv
from verify_layout import symbol_addresses

# Cover the old 16-PC cliff, a capacity-limited point and the long 1/4-PC curves.
POINTS = ((1, 8192), (4, 2048), (4, 4096), (16, 1024), (16, 2048))
LAPS = (12, 24, 48, 96, 192)


def probe_cases(profile, kind, spacing, counts):
    rows, declarations, _ = run.cases(profile, kind, spacing, counts)
    row, = rows
    sites, length = row["sites"], row["length"]
    declarations.append(f'volatile uint32_t probe_warm_iters = {row["warm_iters"]}u;')
    call = (f'pattern(0, branchhist{sites}, {sites}, {length}, SHUFFLED, '
            f'{profile["pattern"]["seed"]}u, probe_warm_iters, {row["iters"]}u);')
    return rows, declarations, [call]


def dimensions(value):
    try:
        n, length = map(int, value.lower().split("x"))
        return run.positive(n), run.positive(length)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected positive SxL, e.g. 4x4096") from exc


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", required=True, type=Path, help="new directory")
    p.add_argument("--gem5", type=Path, help="run default kmhv3 instead of native")
    p.add_argument("--am", type=Path, default=run.REPO.parent / "nexus-am")
    p.add_argument("--jobs", type=int, default=1)
    p.add_argument("--until-stable", action="store_true", help="stop a point after two stable doublings at or beyond 96 periods; gem5 probes run serially in this mode")
    p.add_argument("--extended", action="store_true", help="384/768 periods on three slowly learning points")
    p.add_argument("--points", type=dimensions, nargs="+", help="override the SxL probe points")
    p.add_argument("--laps", type=int, nargs="+", help="override the exact complete warm periods")
    p.add_argument("--repeats", type=int, default=7, help="native independent repeats (odd)")
    p.add_argument("--cpu", type=int, help="Linux logical CPU, with contention checks")
    args = p.parse_args()
    root = args.out.resolve()
    root.mkdir(parents=True)
    if args.gem5:
        args.gem5 = args.gem5.resolve()
        args.binary = args.gem5 / "build/RISCV/gem5.fast"
        env = dict(os.environ, AM_HOME=str(args.am.resolve()), GEM5_HOME=str(args.gem5),
                   GEM5_INCLUDE=str(args.gem5 / "include"), DOTNET_CLI_HOME=str(root),
                   DOTNET_CLI_TELEMETRY_OPTOUT="1")
        dll = root / "generator/AsmGen.dll"
        run.logged(["dotnet", "build", run.REPO / "AsmGen", "-c", "Release", "-o", dll.parent,
                    "-p:NuGetAudit=false"], root, env, root / "dotnet.log")
    reference = json.loads((run.HERE / "round4.json").read_text())
    summary, pending, samples, images = [], [], [], []
    points = ((1, 8192), (4, 4096), (16, 2048)) if args.extended else POINTS
    points = args.points or points
    budgets = args.laps or ((384, 768) if args.extended else LAPS)
    if args.until_stable and not (args.laps or args.extended):
        budgets = (*LAPS, 384, 768, 1536)
    if list(budgets) != sorted(set(budgets)) or min(budgets) <= 0 or len(set(points)) != len(points):
        p.error("choose distinct probe points and positive, increasing lap counts")
    decisions = []
    for sites, length in points:
        normalized_hashes = set()
        history = []
        previous_plateau = None
        stop_reason = "budget_limit"
        for laps in budgets:
            path = root / f"p{sites}-l{length}-w{laps}"
            path.mkdir()
            profile = dict(reference, warm_ops=1, pattern=dict(reference["pattern"], sites=[sites],
                           lengths=[length], min_warm_laps=laps, variants=["shuffled"]))
            spec = path / "profile.json"
            spec.write_text(json.dumps(profile, indent=2) + "\n")
            if args.gem5:
                job, = run.series(profile, ["pattern"])
                directory, rows = run.build(job, profile, dll, path, env, probe_cases)
                symbols = symbol_addresses(directory / "build/frontend-riscv64-xs.elf")
                binary = bytearray((directory / "build/frontend-riscv64-xs.bin").read_bytes())
                offset = symbols["probe_warm_iters"] - symbols["_start"]
                if struct.unpack_from("<I", binary, offset)[0] != length * laps:
                    raise ValueError("Unexpected initial warmup count in raw image")
                digest = hashlib.sha256(binary).hexdigest()
                struct.pack_into("<I", binary, offset, 0)
                normalized = hashlib.sha256(binary).hexdigest()
                normalized_hashes.add(normalized)
                images.append(dict(sites=sites, length=length, laps=laps, image_sha256=digest,
                                   normalized_sha256=normalized, word_offset=offset,
                                   loop_pc=hex(symbols[f"branchhist{sites}_loop"])))
                if args.until_stable:
                    measured = run.simulate((directory, rows), args, env)
                    summary.extend(measured)
                else:
                    pending.append((directory, rows))
            else:
                out = path / "native"
                cmd = ["--only", "pattern",
                       "--out", out, "--profile", spec, "--repeats", str(args.repeats)]
                if args.cpu is not None:
                    cmd += ["--cpu", str(args.cpu), "--quiet-log", path / "scheduler.csv"]
                run_native.main(list(map(str, cmd)), case_builder=probe_cases)
                with (out / "measurements.csv").open() as f:
                    measured = list(csv.DictReader(f))
                    summary.extend(measured)
                with (out / "samples.csv").open() as f:
                    samples.extend(csv.DictReader(f))
            if args.until_stable:
                history.extend(measured)
                verdict, = check_warmup.assess(history)
                if verdict["status"] == "plateau":
                    if laps >= 96 and previous_plateau == laps // 2:
                        stop_reason = "two_stable_doublings"
                        break
                    previous_plateau = laps
                else:
                    previous_plateau = None
        if args.until_stable:
            decisions.append(dict(sites=sites, length=length, warm_periods=laps, reason=stop_reason))
        if len(normalized_hashes) > 1:
            raise ValueError(f"Probe images differ outside the warmup word at {sites} x {length}")
    if args.gem5:
        write_csv(root / "images.csv", images)
        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            for rows in pool.map(lambda job: run.simulate(job, args, env), pending):
                summary.extend(rows)
    if decisions:
        write_csv(root / "stopping.csv", decisions)
    if samples:
        write_csv(root / "samples.csv", samples)
    write_csv(root / "measurements.csv", summary)
    check_warmup.write(root / "convergence.csv", check_warmup.assess(summary))


if __name__ == "__main__":
    main()
