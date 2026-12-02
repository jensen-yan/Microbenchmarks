"""Check for competing work on a Linux physical core around each pinned child."""
import csv
import os
from datetime import datetime, timezone
from pathlib import Path
import resource
import subprocess
import time


def usage(cpus):
    runtime = {}
    ticks = {}
    for line in Path("/proc/schedstat").read_text().splitlines():
        fields = line.split()
        if fields[0] in cpus:
            runtime[fields[0]] = int(fields[7])
    for line in Path("/proc/stat").read_text().splitlines():
        fields = line.split()
        if fields[0] in cpus:
            # Count user, nice, system, IRQ, softirq and steal. Guest is part of user.
            ticks[fields[0]] = sum(int(fields[i]) for i in (1, 2, 3, 6, 7, 8))
    if runtime.keys() != cpus or ticks.keys() != cpus:
        raise RuntimeError("CPU accounting missing in /proc/schedstat or /proc/stat")
    return runtime, ticks


def child_ns():
    r = resource.getrusage(resource.RUSAGE_CHILDREN)
    return round((r.ru_utime + r.ru_stime) * 1e9)


def measured(cmd, cpu, log, series, repeat):
    topology = Path(f"/sys/devices/system/cpu/cpu{cpu}/topology/thread_siblings")
    mask = int(topology.read_text().replace(",", ""), 16)
    core = {f"cpu{i}" for i in range(mask.bit_length()) if mask & (1 << i)}
    target = f"cpu{cpu}"
    ns_per_tick = 1e9 / os.sysconf("SC_CLK_TCK")
    for attempt in range(1, 11):
        stamp = datetime.now(timezone.utc).isoformat()
        before, tick_before = usage(core)
        used = child_ns()
        start = time.monotonic_ns()
        output = subprocess.check_output(cmd, text=True)
        wall = time.monotonic_ns() - start
        child = child_ns() - used
        after, tick_after = usage(core)
        sibling = sum(after[k] - before[k] for k in core if k != target)
        busy = after[target] - before[target]
        # taskset runs briefly before binding. Allow 1 ms of accounting skew,
        # then at most 1% of wall time on either thread for other work.
        limit = 1_000_000 + wall * .01
        # schedstat can stay unchanged while a competitor runs continuously.
        # /proc/stat supplies independent busy ticks with one tick of rounding.
        target_ticks = tick_after[target] - tick_before[target]
        sibling_ticks = sum(tick_after[k] - tick_before[k] for k in core if k != target)
        tick_excess = max(target_ticks * ns_per_tick - child, sibling_ticks * ns_per_tick)
        accepted = max(busy - child, sibling) <= limit and tick_excess <= limit + ns_per_tick
        row = dict(utc=stamp, series=series, repeat=repeat, attempt=attempt, cpu=cpu,
                   wall_ns=wall, child_ns=child, target_busy_ns=busy,
                   sibling_busy_ns=sibling, target_busy_ticks=target_ticks, sibling_busy_ticks=sibling_ticks,
                   accepted=int(accepted))
        first = not log.exists()
        with log.open("a", newline="") as stream:
            w = csv.DictWriter(stream, row, lineterminator="\n")
            if first:
                w.writeheader()
            w.writerow(row)
        if accepted:
            return output
        time.sleep(1)
    raise RuntimeError(f"CPU {cpu} busy in ten attempts at {series} repeat {repeat}, see {log}")
