#!/usr/bin/env python3
"""Overlay unchanged BTB and RAS sweeps with the separately labelled earlier M4 run."""
import hashlib
import json
import re
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from compare import btb, load, ras


def main():
    archived = HERE.parent / "m4"
    meta = json.loads((archived / "run.json").read_text())
    for name in ("AsmGen/DataFiles/frontend-aarch64.inc", "XSGem5/native/main.c",
                 "XSGem5/native/calibrate.S", "XSGem5/native/timing.h"):
        source = (HERE.parents[2] / name).read_bytes()
        if name.endswith("main.c"):
            # The archived chain driver predates the optional indirect workload.
            source = re.sub(rb"^#ifdef HAS_INDIRECT\n.*?^#endif\n\n", b"", source, flags=re.M | re.S)
        if hashlib.sha256(source).hexdigest() != meta["source_sha256"][name]:
            raise ValueError(f"Archived native kernel/driver differs: {name}")
    sets = []
    for label, directory in [("kmhv3", HERE / "kmhv3"), ("Zen 4", HERE / "zen4"),
                             ("M4 (earlier run, calibrated)", archived)]:
        data = {k: v for k, v in load(directory).items() if k.suite in ("btb", "ras")}
        if sets:
            ref = sets[0][1]
            if data.keys() != ref.keys() or any(v[2:] != ref[k][2:] for k, v in data.items()):
                raise ValueError(f"Historical sweep or budgets differ for {label}")
        sets.append((label, data))
    out = HERE / "archived-m4"
    out.mkdir(exist_ok=True)
    btb(sets, out)
    ras(sets, out)


if __name__ == "__main__":
    main()
