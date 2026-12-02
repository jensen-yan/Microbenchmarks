#!/usr/bin/env python3
"""Cross-assemble the Darwin kernels and execute every Linux AArch64 ROI under QEMU."""
import argparse
import csv
import json
from pathlib import Path
import subprocess
import tempfile

from indirect import check_record
from run import HERE, cases, series
from run_native import ASM, assembly

# QEMU user mode has no hardware PMU. Exercise the same driver and checks with
# the timer calls removed, including both warm and measured invocation counts.
TIMING = """#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
static void init_timer(void) {}
static void before_warmup(void) {}
static uint64_t start_timer(void) { return 0; }
static void finish(unsigned id, uint64_t start, uint64_t ones) {}
"""


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cc", default="aarch64-linux-gnu-gcc", help="Linux cross compiler")
    p.add_argument("--clang", default="clang", help="Clang with Mach-O AArch64 support")
    p.add_argument("--qemu", default="qemu-aarch64")
    p.add_argument("--profile", type=Path, default=HERE / "indirect.json")
    p.add_argument("--out", type=Path, required=True, help="functional checks CSV")
    args = p.parse_args()
    profile = json.loads(args.profile.read_text())
    checked = []
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        (path / "main.c").write_text((HERE / "native/main.c").read_text())
        (path / "timing.h").write_text(TIMING)
        for name, kind, targets, counts in series(profile, ["indirect"]):
            rows, decl, calls = cases(profile, kind, targets, counts)
            (path / "cases.h").write_text("\n".join(decl) + "\n")
            (path / "run_cases.inc").write_text("static void run_cases(void) {\n" +
                                                "\n".join(calls) + "\n}\n")
            src = path / "kernels.S"
            src.write_text(assembly("aarch64", kind, targets, counts, True))
            subprocess.run([args.clang, "-target", "arm64-apple-macos11", "-I", ASM,
                            "-c", src, "-o", path / "darwin.o"], check=True)
            src.write_text(assembly("aarch64", kind, targets, counts, False))
            exe = path / "check"
            subprocess.run([args.cc, "-O2", "-static", "-I", HERE, "-I", ASM,
                            path / "main.c", src, "-o", exe], check=True)
            output = subprocess.check_output([args.qemu, exe], text=True).splitlines()
            if len(output) != len(rows):
                raise ValueError(f"Missing QEMU rows in {name}")
            for i, (line, row) in enumerate(zip(output, rows)):
                tag, idx, *values = line.split()
                if tag != "CNC_IND" or int(idx) != i:
                    raise ValueError(f"Unexpected QEMU output: {line}")
                checked.append(dict(**row, **check_record(row, values)))
            print(f"{name}: Mach-O assembled, {len(rows)} AArch64 ELF points verified", flush=True)
    with args.out.open("x", newline="") as f:
        writer = csv.DictWriter(f, checked[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(checked)


if __name__ == "__main__":
    main()
