"""Check for competing work on a Linux physical core around each pinned child."""
import csv
from datetime import datetime, timezone
from pathlib import Path
import resource
import subprocess
import time


def runtimes(cpus):
    values = {k: int(v[6]) for line in Path("/proc/schedstat").read_text().splitlines()
              if line.startswith("cpu") for k, *v in [line.split()] if k in cpus}
    if values.keys() != cpus:
        raise RuntimeError("CPU runtime missing in /proc/schedstat")
    return values


def child_ns():
    r = resource.getrusage(resource.RUSAGE_CHILDREN)
    return round((r.ru_utime + r.ru_stime) * 1e9)


def measured(cmd, cpu, log, series, repeat):
    topology = Path(f"/sys/devices/system/cpu/cpu{cpu}/topology/thread_siblings")
    mask = int(topology.read_text().replace(",", ""), 16)
    core = {f"cpu{i}" for i in range(mask.bit_length()) if mask & (1 << i)}
    target = f"cpu{cpu}"
    for attempt in range(1, 11):
        stamp = datetime.now(timezone.utc).isoformat()
        before = runtimes(core)
        used = child_ns()
        start = time.monotonic_ns()
        output = subprocess.check_output(cmd, text=True)
        wall = time.monotonic_ns() - start
        child = child_ns() - used
        after = runtimes(core)
        sibling = sum(after[k] - before[k] for k in core if k != target)
        busy = after[target] - before[target]
        # taskset runs briefly before binding. Allow 1 ms of accounting skew,
        # then at most 1% of wall time on either thread for other work.
        limit = 1_000_000 + wall * .01
        accepted = max(busy - child, sibling) <= limit
        row = dict(utc=stamp, series=series, repeat=repeat, attempt=attempt, cpu=cpu,
                   wall_ns=wall, child_ns=child, target_busy_ns=busy,
                   sibling_busy_ns=sibling, accepted=int(accepted))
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
