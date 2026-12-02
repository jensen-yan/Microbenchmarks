#!/usr/bin/env python3
"""Validate each ROI, attribute FTQ markers to the requested A->B edges."""
import argparse
from collections import Counter
from configparser import RawConfigParser
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import subprocess

from kernels import Case, write_csv
from sim import MODES

BP = "system.cpu.branchPred."
PAIR = BP + "pairtage."
FIELDS = {"roi_cycles": "system.cpu.numCycles", "enqueued": BP+"secondBlockEnqueued",
          "run_ahead": BP+"secondBlockRunAhead", "ftq_full": BP+"secondBlockFtqFull",
          "fetch_attempts": "system.cpu.fetch.twoFetchAttempts", "crossed": "system.cpu.fetch.twoFetchSuccesses",
          "cond": BP+"condNum", "cond_miss": BP+"condMiss", "s2": BP+"predsOfEachStage::1",
          "icache_hits": "system.cpu.icache.demandHits::total", "icache_access": "system.cpu.icache.demandAccesses::total"}
for stat in ["lookups", "twoTakenCandidates", "twoTakenSquashes", "trainNoTableFree",
             "trainAllocateEvicted", "trainSecondStrengthen", "trainSecondReplace"]:
    FIELDS[stat] = PAIR + stat
for i in range(11):
    FIELDS[f"conf{i}"] = PAIR + f"providerConfidence::{i}"
for kind in ["cond_branch", "direct_call", "indirect_call", "return", "direct_jump", "indirect_jump"]:
    FIELDS[kind+"_count"] = BP+"branchClassCounts::"+kind


def read_roi(path):
    blocks = (path/"stats.txt").read_text().split("Begin Simulation Statistics")
    if len(blocks) != 3:
        raise ValueError(f"Expected ROI plus exit dump at {path}")
    lines = blocks[1].split("End Simulation Statistics")[0].splitlines()
    return {words[0]:int(words[1]) for l in lines
            if len(words := l.split()) >= 2 and words[1].isdigit()}


def site_pcs(image, c):
    syms = {}
    for line in subprocess.check_output(["riscv64-linux-gnu-nm", "-n", image], text=True).splitlines():
        cols = line.split()
        if len(cols) == 3:
            syms[cols[2]] = int(cols[0],16)
    sites = {}
    for i in range(c.pairs):
        a, b = syms[f"siteA{i}"], syms[f"siteB{i}"]
        if b-a != c.gap * (-1 if c.backwards else 1):
            raise ValueError(f"Incorrect A/B spacing at {c.name}/{i}")
        apc = a + (8 if c.a == "ind" else 0)
        bpc = b + (c.nops+c.nt)*4 + {"ind":8,"change":12,"bit":16}.get(c.b,0)
        sites[bpc] = (apc,b)
    return sites


def edges(db, bounds, sites, c, laps):
    db.row_factory = sqlite3.Row
    # Retired branch events define ROI membership even when enqueue preceded reset.
    blocks = {r["fsqId"]:r for r in db.execute("""
        SELECT fsqId,startPC,isTwoTakenBlock,isTwoFetchBlock,enqTick
        FROM FETCHBLOCKTRACE WHERE commitInstNum>0""")}
    branches = db.execute("""SELECT fsqId,controlPC,target,mispred,taken FROM BPTRACE
                             WHERE tick BETWEEN ? AND ? ORDER BY ID""", bounds)
    a_pcs = {a for a,b in sites.values()}
    per_lap, last_a = [], None
    counts = Counter()
    for r in branches:
        pc = r["controlPC"]
        if pc in a_pcs:
            last_a = r
        if pc not in sites:
            continue
        apc,b = sites[pc]
        if last_a is None or last_a["controlPC"] != apc or last_a["target"] != b:
            raise ValueError(f"Unexpected dynamic predecessor at {c.name}/{pc:x}")
        a_id, b_id = last_a["fsqId"], r["fsqId"]
        first, second = blocks[a_id], blocks[b_id]
        adjacent = b_id == a_id+1 and second["startPC"] == b
        same = adjacent and second["isTwoTakenBlock"] and first["enqTick"] == second["enqTick"]
        crossed = adjacent and second["isTwoFetchBlock"]
        counts.update(b_visits=1, b_taken=r["taken"], b_miss=r["mispred"],
                      ab_enqueued=int(same), ab_crossed=int(crossed), ab_both=int(same and crossed))
        if counts["b_visits"] == c.pairs:
            per_lap.append(dict(lap=len(per_lap)+1, **counts))
            counts.clear()
    if counts or len(per_lap) != laps:
        raise ValueError(f"Incomplete committed pairs {c.name}: {len(per_lap)} vs {laps}")
    return per_lap


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("run", type=Path)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    manifest = json.loads((args.run/"run.json").read_text())
    rows, traces, transient = [], [], []
    for case in manifest["cases"]:
        c = Case(**{k:case[k] for k in Case.__dataclass_fields__})
        path = args.run/c.name
        laps, warm = case["iters"], case["warm_iters"]
        visits = c.pairs*laps
        image = path/"build/frontend-riscv64-xs.bin"
        if hashlib.sha256(image.read_bytes()).hexdigest() != case["sha256"]:
            raise ValueError(f"Image hash mismatch {image}")
        sites = site_pcs(image.with_suffix(".elf"), c)
        for mode in MODES:
            dest = path/mode
            cfg = RawConfigParser(strict=False)
            cfg.read(dest/"config.ini")
            pair = BP+"pairtage"
            enabled = mode in ("both","pred")
            flags = (cfg.getboolean(pair,"enabled"), cfg.getboolean(pair,"enableTwoTaken"),
                     cfg.getboolean("system.cpu","enableTwoFetch"))
            assert flags == (enabled, enabled, mode in ("both","fetch"))
            assert cfg.getint(pair,"confidenceSaturate") == 10 and cfg.getint("system.cpu","twoFetchMaxBytes") == 64
            log = (dest/"gem5.log").read_text()
            match = re.findall(r"^TT_ROW (\d+) (\d+)$", log, re.M)
            assert len(match)==1 and "TT_DONE" in log and "because m5_exit instruction" in log
            cycles, check = map(int, match[0])
            assert check == case["checksum"]
            stats = read_roi(dest)
            row = dict(case=c.name, mode=mode, pairs=c.pairs, warm=warm, laps=laps,
                       operations=2*visits, cycles=cycles, checksum=check, cycles_per_branch=cycles/(2*visits))
            row.update({k:stats[v] for k,v in FIELDS.items()})
            assert row["cond"] == laps + visits*((c.a=="cond")+(c.b in ("cond","bit"))+c.nt), (dest,row["cond"])
            assert row["indirect_jump_count"] == visits*((c.a=="ind")+(c.b in ("ind","change")))
            calls = int(c.b in ("ret","call"))*visits
            assert row["return_count"] == row["direct_call_count"] == 1+calls
            rows.append(row)
            if c.pairs == 16 or c.pattern:
                bounds = (stats["finalTick"]-stats["simTicks"], stats["finalTick"])
                with sqlite3.connect(f"file:{dest/'bp.db'}?mode=ro", uri=True) as db:
                    by_lap = edges(db, bounds, sites, c, laps)
                sums = {k:sum(r[k] for r in by_lap) for k in by_lap[0] if k != "lap"}
                traces.append(dict(case=c.name,mode=mode,**sums))
                if c.name in ("cold","switch","stay"):
                    transient.extend(dict(case=c.name,mode=mode,**r) for r in by_lap)
    write_csv(args.out/"kmhv3.csv", rows)
    write_csv(args.out/"edges.csv", traces)
    write_csv(args.out/"laps.csv", transient)
    (args.out/"run.json").write_text(json.dumps(manifest,indent=2)+"\n")


if __name__ == "__main__":
    main()
