#!/usr/bin/env python3
# run_vivado_ppa.py
# Runs synth/scripts/timing_gate.tcl for each (scope, CFG_MODE), one private work directory per run, in parallel.

import argparse
import hashlib
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VIVADO = Path(r"C:\AMDDesignTools\2026.1\Vivado\bin\vivado.bat")
PART = "xc7z020clg400-1"
PERIOD = "10.000"
IMEM_BRAM_TILES = 4  # 4096 x 32 bit
IMEM_HEX = ROOT / "sim_build" / "phase3" / "bench_imem.hex"
TOPS = {"soc": "top_module_axi", "ip": "aes256_axi"}
SUFFIXES = ("gate.txt", "util.txt", "hier_util.txt", "summary.txt", "route.txt", "top3.txt", "power.txt", "xdc", "vivado.log")


def input_error(dirty: list[str], image: Path) -> str | None:
    if dirty:
        return f"uncommitted changes: {' '.join(line[3:] for line in dirty)}"
    return None if image.is_file() else f"{image}: missing, run sw/build_bench.py"


def memory_error(scope: str, util_text: str) -> str | None:
    if scope != "soc":
        return None
    match = re.search(r"^\|\s*Block RAM Tile\s*\|\s*([\d.]+)", util_text, re.MULTILINE)
    tiles = float(match.group(1)) if match else 0.0
    return None if tiles >= IMEM_BRAM_TILES else f"BRAM tiles {tiles:g} < {IMEM_BRAM_TILES}: firmware image did not reach the IMEM"


def run_tag(tag: str, work_root: Path, out_dir: Path) -> tuple[str, int]:
    scope, cfg = tag.split("_cfg")
    work = work_root / tag
    # Reports of an earlier run must not survive a run that dies half way.
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    for suffix in SUFFIXES:
        (out_dir / f"{tag}.{suffix}").unlink(missing_ok=True)

    cmd = [str(VIVADO), "-mode", "batch", "-nojournal", "-log", f"{tag}.vivado.log",
           "-source", str(ROOT / "synth" / "scripts" / "timing_gate.tcl"), "-tclargs",
           TOPS[scope], PART, tag, ROOT.as_posix(), PERIOD, IMEM_HEX.as_posix(), cfg]
    proc = subprocess.run(cmd, cwd=work, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for suffix in SUFFIXES:
        src = work / f"{tag}.{suffix}"
        if src.is_file():
            shutil.copy2(src, out_dir / src.name)
    log = work / f"{tag}.vivado.log"
    passed = proc.returncode == 0 and "\nTIMING_GATE_PASS" in log.read_text(encoding="utf-8", errors="replace")
    util = work / f"{tag}.util.txt"
    problem = memory_error(scope, util.read_text(encoding="utf-8") if util.is_file() else "")
    if problem:
        passed = False
        print(f"{tag}: {problem}", flush=True)
    gate = work / f"{tag}.gate.txt"
    print(f"{tag}: exit={proc.returncode} {'PASS' if passed else 'FAIL'} "
          f"{gate.read_text().strip() if gate.is_file() else 'no gate.txt'}", flush=True)
    return tag, 0 if passed else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="OOC post-route runs for SoC/IP x CFG_MODE")
    parser.add_argument("--tags", nargs="+", default=[f"{s}_cfg{c}" for s in TOPS for c in (0, 1, 2)])
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--out", type=Path, default=ROOT / "synth" / "fpga_reports" / "aes")
    args = parser.parse_args()

    dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no", "--", "rtl", "synth/scripts"],
                           cwd=ROOT, capture_output=True, text=True).stdout.splitlines()
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    print(f"Commit: {head} dirty_files_in_rtl_synth={len(dirty)}", flush=True)
    problem = input_error(dirty, IMEM_HEX)
    if problem:
        print(f"PPA_RUNS_REFUSED {problem}")
        return 1
    print(f"imem_sha256={hashlib.sha256(IMEM_HEX.read_bytes()).hexdigest()}", flush=True)
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        results = list(pool.map(lambda t: run_tag(t, ROOT / "sim_build" / "vivado", args.out.resolve()), args.tags))
    failed = [tag for tag, rc in results if rc]
    print(f"PPA_RUNS total={len(results)} failed={len(failed)} {' '.join(failed)}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
