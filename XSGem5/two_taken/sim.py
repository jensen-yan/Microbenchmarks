#!/usr/bin/env python3
"""One independently booted AM image per case, reused by all four configurations."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys

from kernels import HERE, ROOT, cases, prepare, rounds
sys.path.insert(0, str(HERE.parent))
from run import logged, revision, SIM_FLAGS

P = "system.cpu[0]."
PAIR = [P+"branchPred.pairtage.enabled=True", P+"branchPred.pairtage.enableTwoTaken=True"]
FETCH = [P+"enableTwoFetch=True"]
MODES = {"off": [], "pred": PAIR, "fetch": FETCH, "both": PAIR + FETCH}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary", type=Path, required=True)
    p.add_argument("--gem5", type=Path, help="default: derive from build/RISCV binary")
    p.add_argument("--am", type=Path, default=ROOT.parent / "nexus-am")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--only", nargs="+", choices=[c.name for c in cases()])
    args = p.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True)
    binary = args.binary.resolve(strict=True)
    gem5 = args.gem5.resolve() if args.gem5 else binary.parents[2]
    am = args.am.resolve()
    env = dict(os.environ, AM_HOME=str(am), GEM5_HOME=str(gem5), GEM5_INCLUDE=str(gem5/"include"),
               PYTHONDONTWRITEBYTECODE="1")
    selected = [c for c in cases() if not args.only or c.name in args.only]
    manifest = dict(gem5=revision(gem5), nexus_am=revision(am), binary=str(binary),
                    binary_sha256=hashlib.sha256(binary.read_bytes()).hexdigest(),
                    script="configs/example/kmhv3.py", flags=SIM_FLAGS, params=MODES, cases=[])
    def simulate(c, mode, path, image):
        dest = path / mode
        dest.mkdir()
        cmd = [binary, "--outdir", dest, "--listener-mode=off", gem5/manifest["script"],
               *SIM_FLAGS, f"--generic-rv-cpt={image}"]
        if c.pairs == 16 or c.pattern:
            cmd += ["--enable-bp-db", "fetchblock", "basic"]
        for param in MODES[mode]:
            cmd += ["-P", param]
        logged(cmd, dest, env, dest/"gem5.log")
        if "TT_DONE" not in (dest/"gem5.log").read_text(errors="replace"):
            raise RuntimeError(f"Guest did not finish: {dest}")
        print(c.name, mode, flush=True)
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        futures = []
        for c in selected:
            path = out / c.name
            path.mkdir()
            warm, laps = rounds(c)
            expected = prepare(path, c, "riscv", warm, laps)
            shutil.copy(HERE/"bench.c", path/"guest.c")
            logged(["make", "-s", "-f", HERE.parent/"Makefile", "ARCH=riscv64-xs",
                    "LINUX_GNU_TOOLCHAIN=1", "MARCH=rv64gc", "image"], path, env, path/"make.log")
            image = path/"build/frontend-riscv64-xs.bin"
            manifest["cases"].append(dict(**asdict(c), warm_iters=warm, iters=laps,
                                         checksum=expected, sha256=hashlib.sha256(image.read_bytes()).hexdigest()))
            for mode in MODES:
                futures.append(pool.submit(simulate, c, mode, path, image))
            for f in futures:
                if f.done():
                    f.result()
        (out/"run.json").write_text(json.dumps(manifest, indent=2)+"\n")
        for f in futures:
            f.result()


if __name__ == "__main__":
    main()
