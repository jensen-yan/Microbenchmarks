"""Shared physical layout and cases for the three AsmGen instruction templates."""
from dataclasses import dataclass, replace
from pathlib import Path
import random

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TEMPLATES = ROOT / "AsmGen/DataFiles"


@dataclass(frozen=True)
class Case:
    name: str
    a: str = "cond"
    b: str = "cond"
    pairs: int = 16
    gap: int = 16       # absolute A-to-B entry distance
    onward: int = 16    # residual bytes per cell, after gap
    backwards: bool = False
    nops: int = 0       # executed in B before its exit
    nt: int = 0
    pattern: str = ""
    warm: int = 0
    laps: int = 0
    offset: int = 0     # second indirect target moves by four bytes


def cases():
    base = Case("cond-cond")
    types = [base, *(replace(base, name=a+"-"+b, a=a, b=b)
                     for a, b in [("cond", "jump"), ("jump", "cond"), ("jump", "jump"),
                                  ("cond", "ind"), ("ind", "cond"), ("cond", "call"),
                                  ("cond", "ret"), ("call", "ret")])]
    yield from types
    for gap in [8, 32, 56, 60, 64, 68, 96]:
        yield replace(base, name=f"gap-{gap}", gap=gap)
    for gap in [16, 96]:
        yield replace(base, name=f"back-{gap}", gap=gap, backwards=True)
    yield replace(base, name="far-onward", onward=96)
    for n in [0, 2, 6, 12]:
        yield replace(base, name=f"body-{n}", gap=16, onward=80, nops=n)
    for n in [1, 3]:
        yield replace(base, name=f"nt-{n}", gap=16, onward=80, nt=n)
    for n in [64, 128, 512, 2048, 4096]:
        yield replace(base, name=f"pairs-{n}", pairs=n)
    for mode in ["ones", "alternate", "random"]:
        # Odd site count rotates each static B through all 1024 input positions.
        yield replace(base, name="dir-"+mode, pairs=15, gap=16, onward=48, b="bit", pattern=mode,
                      warm=1024, laps=2048)
    for n in [1, 4, 8, 10, 12, 16, 24, 32, 64]:
        yield replace(base, name="cold" if n == 64 else f"cold-{n}", laps=n)
    for change in [0, 4]:
        yield replace(base, name="switch" if change else "stay", b="change",
                      onward=32, warm=256, laps=64, offset=change)


def rounds(c):
    if c.laps:
        return c.warm, c.laps
    return max(24, 4096 // c.pairs), max(32, 16384 // c.pairs)


def bits(mode):
    data = [0, 1] * 512 if mode in ("alternate", "random") else [1] * 1024
    if mode == "random":
        random.Random(73541).shuffle(data)
    return data


def assembly(c, isa):
    out = [".text", (TEMPLATES / f"two-taken-{isa}.inc").read_text(),
           "#ifdef __APPLE__", ".globl _tt_kernel", "_tt_kernel:", "#else",
           ".globl tt_kernel", "tt_kernel:", "#endif", "tt_init"]
    prefix = 16 if c.b == "ret" and c.a != "call" else 0
    stride = prefix + c.gap + c.onward
    out += ["tt_jump entry0", ".p2align 7", "tt_cells:"]
    def slot(offset, label):
        out.extend([f".org tt_cells+{offset}", label + ":"])
    for i in range(c.pairs):
        start = i * stride
        a, b = f"siteA{i}", f"siteB{i}"
        nxt = f"entry{i+1}"
        if prefix:
            slot(start, f"entry{i}")
            out.extend([f"tt_call {a}", f"tt_jump {nxt}"])
        else:
            out.append(f".set entry{i}, {a}")
        apos = start + prefix + (c.gap if c.backwards else 0)
        bpos = start + prefix + (0 if c.backwards else c.gap)
        for pos, first in sorted([(apos, True), (bpos, False)]):
            slot(pos, a if first else b)
            if first:
                out.append(f"tt_{c.a} {b}")
                if c.a == "call":
                    out.append(f"tt_jump {nxt}")
            else:
                if c.pattern:
                    out.append("tt_read")
                out.extend(["nop"] * c.nops + [f"tt_nt {nxt}"] * c.nt)
                if c.b == "ret":
                    out.append("tt_ret")
                elif c.b == "call":
                    out.extend([f"tt_call sub{i}", f"tt_jump {nxt}", f"sub{i}:", "tt_ret"])
                elif c.b == "change":
                    # Two valid landing pads; only the first increments the checksum.
                    out.append(f"tt_change land{i}")
                    slot(start + stride - 8, f"land{i}")
                    out.append("tt_count")
                    if isa == "amd64":  # INC EAX occupies two bytes
                        out.extend(["nop", "nop"])
                    slot(start + stride - 4, f"landAlt{i}")
                    out.append("nop")
                    if isa == "amd64":
                        out.extend(["nop"] * 3)
                else:
                    out.append(f"tt_{c.b} {nxt}")
                    if c.b == "bit":
                        out.extend(["tt_count", f"tt_jump {nxt}"])
    slot(c.pairs * stride, f"entry{c.pairs}")
    out.extend(["tt_loop entry0", "tt_done", "#ifdef __ELF__",
                '.section .note.GNU-stack,"",%progbits', "#endif"])
    return "\n".join(out) + "\n"


def prepare(path, c, isa, warm, laps):
    (path / "kernels.S").write_text(assembly(c, isa))
    data = bits(c.pattern)
    visits = c.pairs * laps
    zeroes = data.count(0) * (visits // 1024) + data[:visits % 1024].count(0)
    expected = visits if c.b == "change" and c.offset == 0 else zeroes
    (path / "case.h").write_text(
        f"static volatile unsigned warm={warm}, laps={laps}, offset={c.offset};\n"
        f"static const unsigned expected={expected};\n"
        + "static const uint8_t input[1024]={" + ",".join(map(str, data)) + "};\n")
    return expected


def write_csv(path, rows):
    import csv
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
