#!/usr/bin/env python3
"""Change one resource on top of the both configuration; reuse the measured image."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from configparser import RawConfigParser
import hashlib
import json
import os
from pathlib import Path
import re

from collect import FIELDS, read_roi
from kernels import write_csv
from sim import MODES, P, logged

TABLE = P+"branchPred.pairtage.tableSizes=[4096]*3"
JUMP = P+'scheduler.IQs[1].oports[1].fu[0].opList[0].opClass="IntJp"'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("run", type=Path)
    p.add_argument("--out", required=True, type=Path)
    args = p.parse_args()
    root = args.run.resolve()
    manifest = json.loads((root/"run.json").read_text())
    binary = Path(manifest["binary"])
    gem5 = binary.parents[2]
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    def simulate(spec):
        name, param = spec
        c = next(c for c in manifest["cases"] if c["name"] == name)
        image = root/name/"build/frontend-riscv64-xs.bin"
        assert hashlib.sha256(image.read_bytes()).hexdigest() == c["sha256"]
        dest = root/name/"control"
        dest.mkdir()
        cmd = [binary, "--outdir", dest, "--listener-mode=off", gem5/manifest["script"],
               *manifest["flags"], f"--generic-rv-cpt={image}"]
        if c["pairs"] == 16:
            cmd += ["--enable-bp-db", "fetchblock", "basic"]
        for override in [*MODES["both"], param]:
            cmd += ["-P", override]
        logged(cmd, dest, env, dest/"gem5.log")
        config = RawConfigParser(strict=False)
        config.read(dest/"config.ini")
        if param == TABLE:
            assert config.get("system.cpu.branchPred.pairtage","tableSizes") == "4096 4096 4096"
        else:
            assert config.get("system.cpu.scheduler.IQs01.oports1.fu.opList","opClass") == "IntJp"
        log = (dest/"gem5.log").read_text()
        assert "TT_DONE" in log
        cycles, check = map(int,re.search(r"^TT_ROW (\d+) (\d+)$", log,re.M).groups())
        assert check == c["checksum"]
        stats = read_roi(dest)
        ops = 2*c["pairs"]*c["iters"]
        return dict(case=name, parameter=param, operations=ops, cycles=cycles, cycles_per_branch=cycles/ops,
                    **{k:stats[v] for k,v in FIELDS.items()})
    jobs = [(n,JUMP) for n in ("cond-cond","jump-jump","cond-ind","ind-cond")]
    jobs += [(f"pairs-{i}", TABLE) for i in (128,512,2048,4096)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(simulate,jobs))
    write_csv(args.out,rows)


if __name__ == "__main__":
    main()
