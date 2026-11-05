#!/usr/bin/env python3
"""
tools/timing_gate.py: Automated Vivado Timing & Resource Gate
Brief T09 / Goal G1 Implementation for RISC-V + Secure MAC

Features:
- Synthesizes and implements top_module_axi and top_module using Vivado 2026.1
- Uses random 2048-word BRAM IMEM contents (deterministic fixed seed) to prevent constant pruning
- Enforces:
    1. WNS >= --min-wns (default: -0.300 ns)
    2. DSP == 0 (zero DSP blocks used)
    3. Regfile Flip-Flops >= 990 (ensuring registers are not pruned away by constant ROM)
- Logs results to reports/remediation/timing_history.csv
- Exits 0 on success, exits 1 on violations
"""

import argparse
import csv
import datetime
import os
import random
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TIMING_DIR = REPO_ROOT / "sim_build" / "timing"
SCRIPTS_DIR = REPO_ROOT / "synth" / "scripts"
REPORTS_CSV = REPO_ROOT / "reports" / "remediation" / "timing_history.csv"

DEFAULT_PART = "xc7z020clg400-1"
DEFAULT_PERIOD = "10.000"
DEFAULT_MIN_WNS = -0.300
DEFAULT_SEED = 42

VIVADO_CANDIDATES = [
    Path(r"C:\AMDDesignTools\2026.1\Vivado\bin\vivado.bat"),
    Path(r"C:\Xilinx\Vivado\2026.1\bin\vivado.bat"),
    Path(r"C:\Xilinx\Vivado\2023.2\bin\vivado.bat"),
]


def find_vivado(custom_path=None):
    if custom_path and Path(custom_path).exists():
        return str(Path(custom_path).resolve())
    which_vivado = shutil.which("vivado")
    if which_vivado:
        return which_vivado
    for p in VIVADO_CANDIDATES:
        if p.exists():
            return str(p)
    return "vivado"


def get_git_commit():
    try:
        r = subprocess.run(
            ["git", "rev-parse", "--short=8", "HEAD"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip()
    except Exception:
        pass
    return "unknown"


def generate_random_imem_hex(hex_path: Path, num_words: int = 2048, seed: int = DEFAULT_SEED):
    rng = random.Random(seed)
    lines = []
    for _ in range(num_words):
        w = rng.randint(0, 0xFFFFFFFF)
        lines.append(f"{w:08x}\n")
    hex_path.parent.mkdir(parents=True, exist_ok=True)
    hex_path.write_text("".join(lines), encoding="utf-8")


def parse_timing_summary(summary_file: Path):
    if not summary_file.exists():
        return None, None
    text = summary_file.read_text(encoding="utf-8", errors="replace")
    
    # Match Design Timing Summary header and table
    # WNS(ns)      TNS(ns) ...
    # -0.255       -2.419 ...
    m = re.search(r"WNS\(ns\)\s+TNS\(ns\)[^\n]*\n[- \t]+\n\s*([-0-9.]+)\s+([-0-9.]+)", text)
    if m:
        return float(m.group(1)), float(m.group(2))
    
    # Alternative match
    m_wns = re.search(r"Worst Negative Slack \(WNS\):\s*([-0-9.]+)\s*ns", text)
    m_tns = re.search(r"Total Negative Slack \(TNS\):\s*([-0-9.]+)\s*ns", text)
    if m_wns and m_tns:
        return float(m_wns.group(1)), float(m_tns.group(2))
    
    return None, None


def parse_worst_path(top3_file: Path):
    if not top3_file.exists():
        return "N/A", "N/A", "N/A"
    text = top3_file.read_text(encoding="utf-8", errors="replace")
    m_slack = re.search(r"Slack\s*\([^)]+\)\s*:\s*([-0-9.]+)ns", text)
    m_src = re.search(r"Source:\s*([^\n\r]+)", text)
    m_dst = re.search(r"Destination:\s*([^\n\r]+)", text)
    slack_val = m_slack.group(1).strip() if m_slack else "N/A"
    src_val = m_src.group(1).strip() if m_src else "N/A"
    dst_val = m_dst.group(1).strip() if m_dst else "N/A"
    return slack_val, src_val, dst_val


def parse_utilization(util_file: Path):
    lut, ff, dsp, bram = None, None, None, None
    if not util_file.exists():
        return None, None, None, None
    text = util_file.read_text(encoding="utf-8", errors="replace")
    
    # Slice LUTs | 2826 | ...
    m_lut = re.search(r"\|\s*Slice LUTs\s*\|\s*(\d+)", text)
    if m_lut:
        lut = int(m_lut.group(1))
        
    # Slice Registers | 2295 | ...
    m_ff = re.search(r"\|\s*Slice Registers\s*\|\s*(\d+)", text)
    if m_ff:
        ff = int(m_ff.group(1))
        
    # DSPs | 0 | ...
    m_dsp = re.search(r"\|\s*DSPs\s*\|\s*(\d+)", text)
    if m_dsp:
        dsp = int(m_dsp.group(1))
        
    # Block RAM Tile | 2 | ... or RAMB36/FIFO | RAMB18
    m_bram = re.search(r"\|\s*Block RAM Tile\s*\|\s*([0-9.]+)", text)
    if m_bram:
        try:
            bram = float(m_bram.group(1))
        except ValueError:
            bram = 0.0
            
    return lut, ff, dsp, bram


def parse_hierarchical_regfile_ff(hier_file: Path):
    if not hier_file.exists():
        return None
    text = hier_file.read_text(encoding="utf-8", errors="replace")
    # |     u_regfile | regfile | 185 | 185 | 0 | 0 | 1024 | ...
    m = re.search(r"\|\s*(?:u_)?regfile\s*\|\s*regfile\s*\|\s*\d+\s*\|\s*\d+\s*\|\s*\d+\s*\|\s*\d+\s*\|\s*(\d+)", text)
    if m:
        return int(m.group(1))
    return None


def run_vivado_build(vivado_bin, top, part, period, hex_path, tag):
    tcl_script = SCRIPTS_DIR / "timing_gate.tcl"
    tcl_script_norm = str(tcl_script.resolve()).replace("\\", "/")
    r_norm = str(REPO_ROOT.resolve()).replace("\\", "/")
    hex_norm = str(hex_path.resolve()).replace("\\", "/")
    
    cmd = [
        vivado_bin,
        "-mode", "batch",
        "-nojournal",
        "-nolog",
        "-source", tcl_script_norm,
        "-tclargs",
        top,
        part,
        tag,
        r_norm,
        str(period),
        hex_norm
    ]
    print(f"\n[{tag}] Running Vivado synthesis & implementation for '{top}'...")
    print(f"Command: {' '.join(cmd)}")
    sys.stdout.flush()
    
    r = subprocess.run(
        cmd,
        cwd=TIMING_DIR,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace"
    )
    
    # Save stdout log
    log_file = TIMING_DIR / f"{tag}.log"
    log_file.write_text(r.stdout + "\n" + r.stderr, encoding="utf-8")
    
    if r.returncode != 0:
        print(f"[{tag}] ERROR: Vivado exited with error code {r.returncode}")
        print(r.stderr[-2000:] if len(r.stderr) > 2000 else r.stderr)
        return False
    return True


def record_history(record):
    REPORTS_CSV.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "timestamp", "commit", "top", "wns", "tns",
        "lut", "ff", "dsp", "bram", "regfile_ff",
        "status", "worst_src", "worst_dst"
    ]
    file_exists = REPORTS_CSV.exists()
    with open(REPORTS_CSV, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if not file_exists:
            writer.writeheader()
        writer.writerow(record)


def main():
    parser = argparse.ArgumentParser(description="Timing & PPA Gate for RISC-V + Secure MAC")
    parser.add_argument("--top", choices=["top_module_axi", "top_module", "all"], default="all",
                        help="Top module to synthesize (default: all)")
    parser.add_argument("--part", default=DEFAULT_PART, help=f"Target FPGA part (default: {DEFAULT_PART})")
    parser.add_argument("--period", default=DEFAULT_PERIOD, help=f"Clock period in ns (default: {DEFAULT_PERIOD})")
    parser.add_argument("--min-wns", type=float, default=DEFAULT_MIN_WNS,
                        help=f"Minimum acceptable WNS in ns (default: {DEFAULT_MIN_WNS})")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help=f"Random seed for IMEM (default: {DEFAULT_SEED})")
    parser.add_argument("--vivado", default=None, help="Custom path to Vivado executable")
    parser.add_argument("--skip-synth", action="store_true", help="Skip Vivado run and parse existing reports")
    args = parser.parse_args()

    TIMING_DIR.mkdir(parents=True, exist_ok=True)
    hex_path = TIMING_DIR / "rnd.hex"
    generate_random_imem_hex(hex_path, num_words=2048, seed=args.seed)
    
    vivado_bin = find_vivado(args.vivado)
    commit = get_git_commit()
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    tops = ["top_module_axi", "top_module"] if args.top == "all" else [args.top]
    results = []
    overall_pass = True

    print("=" * 80)
    print(" TIMING & RESOURCE QUALITY GATE (Brief T09 / Goal G1)")
    print(f" Target Part : {args.part} | Period: {args.period} ns | Min WNS: {args.min_wns} ns")
    print(f" IMEM Source : Random BRAM (2048 words, seed {args.seed})")
    print(f" Vivado Exec : {vivado_bin}")
    print(f" Git Commit  : {commit}")
    print("=" * 80)

    for top in tops:
        tag = f"{top}_z020"
        summary_file = TIMING_DIR / f"{tag}.summary.txt"
        util_file = TIMING_DIR / f"{tag}.util.txt"
        hier_file = TIMING_DIR / f"{tag}.hier_util.txt"
        top3_file = TIMING_DIR / f"{tag}.top3.txt"

        if not args.skip_synth:
            ok = run_vivado_build(vivado_bin, top, args.part, args.period, hex_path, tag)
            if not ok:
                overall_pass = False
                results.append({
                    "top": top, "wns": None, "tns": None, "lut": None, "ff": None,
                    "dsp": None, "bram": None, "regfile_ff": None, "status": "BUILD_FAILED",
                    "worst_src": "N/A", "worst_dst": "N/A"
                })
                continue

        wns, tns = parse_timing_summary(summary_file)
        lut, ff, dsp, bram = parse_utilization(util_file)
        regfile_ff = parse_hierarchical_regfile_ff(hier_file)
        slack_val, worst_src, worst_dst = parse_worst_path(top3_file)

        # Verification rules
        checks_passed = True
        fail_reasons = []

        if wns is None or wns < args.min_wns:
            checks_passed = False
            fail_reasons.append(f"WNS {wns} ns < {args.min_wns} ns")

        if dsp is None or dsp > 0:
            checks_passed = False
            fail_reasons.append(f"DSP count {dsp} > 0")

        # Regfile FF check: 31 registers * 32 bits = 992 FFs. Must be >= 990.
        if regfile_ff is not None and regfile_ff < 990:
            checks_passed = False
            fail_reasons.append(f"Regfile FF {regfile_ff} < 990 (indicates constant ROM optimization)")

        status = "PASS" if checks_passed else "FAIL (" + "; ".join(fail_reasons) + ")"
        if not checks_passed:
            overall_pass = False

        res = {
            "top": top, "wns": wns, "tns": tns, "lut": lut, "ff": ff,
            "dsp": dsp, "bram": bram, "regfile_ff": regfile_ff, "status": status,
            "worst_src": worst_src, "worst_dst": worst_dst
        }
        results.append(res)

        # Record to timing_history.csv
        record = {
            "timestamp": timestamp,
            "commit": commit,
            "top": top,
            "wns": f"{wns:.3f}" if wns is not None else "N/A",
            "tns": f"{tns:.3f}" if tns is not None else "N/A",
            "lut": lut if lut is not None else "N/A",
            "ff": ff if ff is not None else "N/A",
            "dsp": dsp if dsp is not None else "N/A",
            "bram": bram if bram is not None else "N/A",
            "regfile_ff": regfile_ff if regfile_ff is not None else "N/A",
            "status": "PASS" if checks_passed else "FAIL",
            "worst_src": worst_src,
            "worst_dst": worst_dst
        }
        record_history(record)

    # Print summary table
    print("\n" + "=" * 105)
    print(f"{'Top Module':<18} | {'WNS (ns)':<9} | {'TNS (ns)':<9} | {'LUT':<6} | {'FF':<6} | {'DSP':<4} | {'BRAM':<5} | {'Regfile FF':<10} | {'Status'}")
    print("-" * 105)
    for r in results:
        w_str = f"{r['wns']:.3f}" if r['wns'] is not None else "N/A"
        t_str = f"{r['tns']:.3f}" if r['tns'] is not None else "N/A"
        l_str = str(r['lut']) if r['lut'] is not None else "N/A"
        f_str = str(r['ff']) if r['ff'] is not None else "N/A"
        d_str = str(r['dsp']) if r['dsp'] is not None else "N/A"
        b_str = str(r['bram']) if r['bram'] is not None else "N/A"
        rf_str = str(r['regfile_ff']) if r['regfile_ff'] is not None else "N/A"
        print(f"{r['top']:<18} | {w_str:<9} | {t_str:<9} | {l_str:<6} | {f_str:<6} | {d_str:<4} | {b_str:<5} | {rf_str:<10} | {r['status']}")
        if r['worst_src'] != "N/A":
            print(f"  Worst path: {r['worst_src']} -> {r['worst_dst']}")
    print("=" * 105)

    if overall_pass:
        print("\n>>> ALL TIMING AND RESOURCE GATES PASSED <<<")
        sys.exit(0)
    else:
        print("\n>>> TIMING GATE VIOLATION DETECTED <<<")
        sys.exit(1)


if __name__ == "__main__":
    main()
