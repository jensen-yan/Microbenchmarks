#!/usr/bin/env python3
"""Assemble the Darwin template and execute the same AArch64 kernel under qemu-user."""
import argparse
from pathlib import Path
import subprocess
import tempfile

from kernels import cases, prepare, rounds, write_csv


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        for c in cases():
            warm,laps = rounds(c)
            expected = prepare(d,c,"aarch64",warm,laps)
            for triple, obj in [("arm64-apple-macos11","darwin.o"), ("aarch64-linux-gnu","kernel.o")]:
                subprocess.run(["clang","-target",triple,"-c",d/"kernels.S","-o",d/obj],check=True)
            (d/"start.c").write_text('#include <stdint.h>\n#include "case.h"\n'
                'extern uint64_t tt_kernel(uint64_t,const uint8_t*,uint64_t);\n'
                'void _start(void) { if(warm) tt_kernel(warm,input,0);\n'
                'register long x0 asm("x0")=tt_kernel(laps,input,offset)!=expected;\n'
                'register long x8 asm("x8")=93; asm volatile("svc 0" :: "r"(x0),"r"(x8)); }\n')
            subprocess.run(["clang","-target","aarch64-linux-gnu","-ffreestanding","-O2","-c",
                            d/"start.c","-o",d/"start.o"],check=True)
            subprocess.run(["mold","-m","aarch64linux","-static","-e","_start",d/"start.o",
                            d/"kernel.o","-o",d/"check"],check=True)
            subprocess.run(["qemu-aarch64",d/"check"],check=True)
            rows.append(dict(case=c.name,warm=warm,laps=laps,expected=expected,macho="assembled",elf="passed"))
    write_csv(args.out,rows)


if __name__ == "__main__":
    main()
