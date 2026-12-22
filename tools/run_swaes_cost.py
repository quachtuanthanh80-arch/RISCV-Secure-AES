#!/usr/bin/env python3
# run_swaes_cost.py
# Runs Vivado out-of-context synthesis for the protected secworks/aes variants and collects LUT, flip-flop and estimated slack.

import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from run_vivado_ppa import VIVADO

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "sim_build" / "swaes_cost"
OUT = ROOT / "reports" / "paper1" / "step5"
FLOPS = {1: 3295, 2: 5466}  # flip-flops of each protection without interface parity, as counted by Yosys
VARIANTS = [(prot, commit, ifp) for prot in (1, 2) for commit in (0, 1) for ifp in (0, 1)]


def core_kept(text: str, prot: int) -> bool:
    return int(re.search(r" ff=(\d+)", text).group(1)) >= FLOPS[prot]


def run(variant: tuple) -> str:
    folder = WORK / "p{}c{}i{}".format(*variant)
    folder.mkdir(parents=True, exist_ok=True)
    result = folder / "cost.txt"
    result.unlink(missing_ok=True)
    done = subprocess.run([str(VIVADO), "-mode", "batch", "-nojournal", "-log", "vivado.log", "-source", str(ROOT / "synth" / "scripts" / "swaes_ooc.tcl"),
                           "-tclargs", *map(str, variant), result.as_posix()], cwd=folder, capture_output=True, text=True, errors="replace")
    if done.returncode or not result.exists():
        return f"COST_FAIL {variant} see {folder / 'vivado.log'}"
    text = result.read_text(encoding="utf-8").strip()
    return text if core_kept(text, variant[0]) else f"COST_FAIL {variant} a core was optimized away: {text}"


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    dirty = len(git("status", "--porcelain", "--", "third_party", "synth/scripts").splitlines())
    with ThreadPoolExecutor(max_workers=3) as pool:
        lines = [f"Commit: {git('rev-parse', 'HEAD')} dirty={dirty} Vivado 2026.1 out-of-context synthesis, xc7z020clg400-1"] + list(pool.map(run, VARIANTS))
    failed = any("COST_FAIL" in line for line in lines)
    lines.append(f"SWAES_COST_EXIT={int(failed)}")
    (OUT / "cost.log").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(lines))
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
