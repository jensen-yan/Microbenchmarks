#!/usr/bin/env python3
"""Check the final linked ELF layout for the BTB and RAS sweeps."""
import argparse
import json
from pathlib import Path
import re
import subprocess

from run import series


def symbol_addresses(elf):
    output = subprocess.check_output(["riscv64-linux-gnu-nm", "-n", elf], text=True)
    return {parts[2]: int(parts[0], 16) for line in output.splitlines()
            if len(parts := line.split()) == 3}


def branch_edges(disassembly):
    # Use the GNU objdump listing that the AM build produced. It uses ABI aliases.
    edge = re.compile(r"\s*([0-9a-f]+):\s+([0-9a-f]+)\s+(j|bnez|beqz)\s+"
                      r"(?:(\w+),)?([0-9a-f]+) <")
    edges = {}
    with disassembly.open() as stream:
        for line in stream:
            if match := edge.match(line):
                pc, raw, opcode, reg, target = match.groups()
                edges[int(pc, 16)] = (opcode, reg, int(target, 16), len(raw) // 2)
    return edges


def require_edge(edges, pc, opcode, reg, target):
    actual = edges.get(pc, ())[:3]
    if actual != (opcode, reg, target):
        raise ValueError(f"At {pc:#x} expected {opcode} {reg or ''} -> {target:#x}, got {actual}")


def check_chain(symbols, edges, kind, spacing, count):
    prefix = f"btb{spacing}{kind.title()}{count}"
    head = symbols[prefix + "_head"]
    opcode, reg = ("bnez", "a1") if kind == "conditional" else ("j", None)
    tail = head + (count - 1) * spacing
    for pc in range(head, tail, spacing):
        require_edge(edges, pc, opcode, reg, pc + spacing)

    back = head
    relays = sorted(pc for label, pc in symbols.items() if label.startswith(prefix + "_back"))
    for pc in relays:
        require_edge(edges, pc, "j", None, back)
        back = pc
    # A two-byte decrement precedes either a conditional back-edge or an exit guard.
    guard = tail + 2
    if edges.get(guard, ())[:2] == ("beqz", "a0"):
        exit_pc = edges[guard][2]
        jump = guard + edges[guard][3]
        require_edge(edges, jump, "j", None, back)
        if jump + edges[jump][3] != exit_pc:
            raise ValueError(f"At {guard:#x} the exit should skip exactly one jump")
    else:
        require_edge(edges, guard, "bnez", "a0", head)
    return len(relays)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, help="output directory produced by run.py")
    root = parser.parse_args().run
    profile = json.loads((root / "profile.json").read_text())
    selected = json.loads((root / "run.json").read_text())["selected"]
    for name, kind, spacing, counts in series(profile, selected):
        elf = root / name / "build/frontend-riscv64-xs.elf"
        symbols = symbol_addresses(elf)
        if symbols["_start"] + elf.with_suffix(".bin").stat().st_size > symbols["_stack_top"]:
            raise ValueError(f"{name}: image overlaps the AM stack")
        if kind == "ras":
            for depth in counts:
                for level in range(depth):
                    label = f"returnstack{depth}_{level}"
                    if symbols[label] % 128:
                        raise ValueError(f"{name}: {label} is not 128-byte aligned")
            print(f"{name}: {sum(counts)} aligned callees")
        elif kind in ("conditional", "unconditional"):
            edges = branch_edges(elf.with_suffix(".txt"))
            hops = sum(check_chain(symbols, edges, kind, spacing, n) for n in counts)
            print(f"{name}: {sum(n - 1 for n in counts)} forward branches, {hops} direct relays")


if __name__ == "__main__":
    main()
