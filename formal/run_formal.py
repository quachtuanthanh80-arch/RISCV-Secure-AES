#!/usr/bin/env python3
"""
File: formal/run_formal.py
SymbiYosys + Z3 formal verification runner for riscv-secure-aes (Gate 4).
"""

import argparse
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

ROOT_DIR = Path(__file__).resolve().parent.parent
FORMAL_DIR = Path(__file__).resolve().parent


@dataclass(frozen=True)
class FormalTarget:
    name: str
    filename: str
    description: str
    tasks: str


FORMAL_TARGETS: List[FormalTarget] = [
    FormalTarget(
        name="cpu_to_axi_master",
        filename="cpu_to_axi_master.sby",
        description="AMBA AXI4-Lite Master compliance",
        tasks="bmc, prove, cover",
    ),
    FormalTarget(
        name="dmem_axi",
        filename="dmem_axi.sby",
        description="AMBA AXI4-Lite Slave DMEM compliance",
        tasks="bmc, prove, cover",
    ),
    FormalTarget(
        name="aes256_axi",
        filename="aes256_axi.sby",
        description="AXI4-Lite Slave compliance, WO KEY/DIN (rdata==0), 1-cycle zeroization",
        tasks="bmc, prove, cover",
    ),
    FormalTarget(
        name="aes256_core",
        filename="aes256_core.sby",
        description="Constant 16-cycle latency, 1-cycle zeroization",
        tasks="bmc, prove, cover",
    ),
]


def to_wsl_path(path: Path) -> str:
    resolved = path.resolve()
    drive = resolved.drive.rstrip(":").lower()
    return "/mnt/" + drive + resolved.as_posix()[2:]


def probe_tool(tool: str) -> Optional[str]:
    native = shutil.which(tool)
    if native:
        return f"native:{native}"
    if sys.platform == "win32" and shutil.which("wsl"):
        proc = subprocess.run(
            ["wsl", "-d", "Ubuntu", "--", "bash", "-c", f"command -v {tool}"],
            capture_output=True,
            text=True,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return f"wsl:{proc.stdout.strip()}"
    return None


def cmd_list() -> int:
    print("riscv-secure-aes Gate 4 Formal Targets (SymbiYosys + Z3):")
    for t in FORMAL_TARGETS:
        sby_path = FORMAL_DIR / t.filename
        status = "PRESENT" if sby_path.is_file() else "MISSING"
        print(f"  - {t.name:<20} [{status}] {t.filename:<24} | {t.tasks} | {t.description}")
    return 0


def cmd_check() -> int:
    ok = True
    print("=== Formal Toolchain Check ===")
    for tool in ("sby", "z3"):
        loc = probe_tool(tool)
        if loc:
            print(f"  [OK] {tool:<6}: {loc}")
        else:
            print(f"  [MISSING] {tool}")
            ok = False

    print("\n=== Formal Target File Check ===")
    missing = 0
    for t in FORMAL_TARGETS:
        sby_path = FORMAL_DIR / t.filename
        if sby_path.is_file():
            print(f"  [OK]      {t.filename}")
        else:
            print(f"  [MISSING] {t.filename} ({t.description})")
            missing += 1

    if missing > 0:
        print(f"\n[NOT READY] {missing}/{len(FORMAL_TARGETS)} .sby files are not yet created.")
        return 1
    if not ok:
        print("\n[NOT READY] Required formal tools (sby/z3) missing.")
        return 1
    print("\n[READY] All formal tools and .sby targets are present.")
    return 0


def count_sby_tasks(sby_file: Path) -> int:
    in_tasks = False
    count = 0
    for raw in sby_file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            in_tasks = (line == "[tasks]")
            continue
        if in_tasks:
            count += 1
    return count


def run_sby(target: FormalTarget, log_dir: Optional[Path]) -> bool:
    sby_file = FORMAL_DIR / target.filename
    print(f"\n=== Running SymbiYosys: {sby_file.name} ===", flush=True)
    if not sby_file.is_file():
        print(f"[MISSING] {sby_file} does not exist.", file=sys.stderr)
        return False

    expected_tasks = count_sby_tasks(sby_file)

    if shutil.which("sby"):
        cmd = ["sby", "-f", sby_file.name]
        cwd = FORMAL_DIR
    elif sys.platform == "win32" and shutil.which("wsl"):
        wsl_dir = to_wsl_path(FORMAL_DIR)
        cmd = ["wsl", "-d", "Ubuntu", "--", "bash", "-c", f"cd '{wsl_dir}' && sby -f '{sby_file.name}'"]
        cwd = ROOT_DIR
    else:
        print("[ERROR] Neither native 'sby' nor 'wsl sby' is available!", file=sys.stderr)
        return False

    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    combined = proc.stdout + (("\n" + proc.stderr) if proc.stderr else "")
    print(combined, end="", flush=True)

    if log_dir is not None:
        log_dir.mkdir(parents=True, exist_ok=True)
        git = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True)
        dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no", "rtl", "formal"], capture_output=True, text=True)
        stamp = f"Commit: {git.stdout.strip()} dirty_files={len(dirty.stdout.splitlines())}\n"
        (log_dir / f"formal_{target.name}.log").write_text(stamp + combined, encoding="utf-8")

    # Reject vacuous/silent/partial success: require exact task count, rc==0, and no unreached covers.
    passed_tasks = combined.count("DONE (PASS, rc=0)")
    has_fail = ("DONE (FAIL" in combined) or ("DONE (ERROR" in combined)
    has_unreached = "Unreached cover" in combined
    passed = (
        (proc.returncode == 0)
        and (expected_tasks > 0)
        and (passed_tasks == expected_tasks)
        and (not has_fail)
        and (not has_unreached)
    )
    print(f"[TASK_SUMMARY] {sby_file.name}: {passed_tasks}/{expected_tasks} tasks passed", flush=True)
    if not passed:
        print(
            f"[FAIL] {sby_file.name} failed (exit={proc.returncode}, "
            f"passed_tasks={passed_tasks}/{expected_tasks}, has_fail={has_fail}, "
            f"has_unreached_cover={has_unreached}).",
            file=sys.stderr,
        )
    return passed


def main() -> int:
    parser = argparse.ArgumentParser(description="Gate 4 SymbiYosys + Z3 runner for riscv-secure-aes")
    parser.add_argument("--list", action="store_true", help="List formal targets and file presence status")
    parser.add_argument("--check", action="store_true", help="Check sby/z3 availability and .sby file presence")
    parser.add_argument(
        "--target",
        action="append",
        choices=[t.name for t in FORMAL_TARGETS],
        help="Run only specified target(s); may be repeated",
    )
    parser.add_argument("--log-dir", type=Path, default=None, help="Directory to save per-target SymbiYosys logs")
    args = parser.parse_args()

    if args.list:
        return cmd_list()
    if args.check:
        return cmd_check()

    selected = (
        [t for t in FORMAL_TARGETS if t.name in args.target]
        if args.target
        else list(FORMAL_TARGETS)
    )

    ok = True
    for t in selected:
        if not run_sby(t, args.log_dir):
            ok = False

    if not ok:
        print("[FAIL] One or more SymbiYosys formal targets failed or are missing!", file=sys.stderr)
        return 1
    print("[PASS] All selected SymbiYosys formal proofs (BMC + Prove + Cover) passed!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
