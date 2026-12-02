"""Indirect branch sweeps. A lap visits every static PC once."""
CHECK_FIELDS = ("observed_indirect", "min_target_hits", "max_target_hits", "period_hash")


def jobs(profile, points):
    for kind, key in (("cyclic", "targets"), ("history", "history_targets")):
        for targets in points(profile[key]):
            if targets > 256:
                raise ValueError("An input byte can select at most 256 targets")
            sites = points(profile["sites"]) if kind == "cyclic" else [1]
            yield f"indirect-{kind}-{targets}", kind, targets, sites


def cases(profile, kind, targets, counts, positive, points):
    conf = profile["indirect"]
    lengths = [targets] if kind == "cyclic" else points(conf["lengths"])
    seed = positive(conf["seed"])
    rows, decl, calls = [], [], []
    max_trace = 0
    for sites in counts:
        if sites * targets > 65536:
            raise ValueError("AArch64 landing IDs must fit a 16-bit immediate")
        symbol = f"indirect{sites}x{targets}"
        decl.append(f"extern uint32_t *{symbol}(uint64_t, const uint8_t *, "
                    "const uint8_t *, uint32_t *);")
        for length in lengths:
            if length % targets:
                raise ValueError("Each period must contain an equal mix of all targets")
            period = length * sites

            def rounds(budget, minimum):
                laps = (positive(profile[budget]) + period - 1) // period
                return positive(length * max(laps, positive(profile[minimum])))

            warm = rounds("warm_ops", "min_warm_laps")
            reps = rounds("measure_ops", "min_measure_laps")
            max_trace = max(max_trace, positive(max(warm, reps) * sites))
            calls.append(f"indirect({len(rows)}, {symbol}, {sites}, {targets}, {length}, "
                         f"{int(kind == 'history')}, {seed}u, {warm}u, {reps}u);")
            rows.append(dict(suite="indirect", variant=kind, spacing=0, sites=sites,
                             length=length, depth=0, warm_iters=warm, iters=reps,
                             operations=sites * reps, targets=targets))
    decl.extend(["#define HAS_INDIRECT", f"#define INPUT_SIZE {max(counts) * max(lengths)}",
                 f"#define HIST_SIZE {max(counts) * targets}", f"#define TRACE_SIZE {max_trace}"])
    return rows, decl, calls


def check_record(row, record):
    count, low, high, fingerprint = map(int, record)
    if (count != row["operations"] or low != high or low != row["iters"] // row["targets"]):
        raise ValueError(f"Indirect landing count mismatch: {record} at {row}")
    return dict(zip(CHECK_FIELDS, (count, low, high, fingerprint)))
