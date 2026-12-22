#!/usr/bin/env python3
# demo.py
# One-command demo: FIPS-197 golden vectors, firmware HW vs SW, live fault injection, then the FMEDA and PPA tables.

import subprocess
import sys
from pathlib import Path, PurePath
from typing import NamedTuple

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "reports" / "phase6" / "demo.log"
REPORTS = (("FMEDA", ROOT / "reports" / "phase4b" / "fmeda_final.md"), ("PPA", ROOT / "reports" / "phase5" / "ppa_table.md"))


class Step(NamedTuple):
    name: str
    command: list[str]
    markers: tuple[str, ...]
    show: tuple[str, ...] = ()


def linux_shell(script: str, root: PurePath = ROOT, platform: str = sys.platform) -> list[str]:
    path = root.as_posix()
    if platform != "win32":
        return ["bash", "-c", f"cd '{path}' && {script}"]
    drive, rest = path.split(":", 1)
    return ["wsl", "-d", "Ubuntu", "--", "bash", "-c", f"cd '/mnt/{drive.lower()}{rest}' && {script}"]


STEPS = [
    Step("NIST FIPS-197 / KAT (Gate 2)", linux_shell("bash tools/gates/run_phase3_gates.sh 2"), ("PHASE3_GATES_EXIT=0",), ("TOTAL pass=",)),
    Step("Build RV32I firmware", [sys.executable, str(ROOT / "sw" / "build_bench.py")], ()),
    Step("Firmware HW vs SW (Gate 2B)", linux_shell("bash tools/gates/run_phase3_gates.sh 2b"), ("PHASE3_GATES_EXIT=0",), ("BENCH_COLD", "BENCH_WARM")),
    Step("Live fault demo (CFG 1)", linux_shell("bash tools/gates/run_fi_demo.sh 1"), ("FI_DEMO_PASS",), ("DEMO_NO", "DEMO_TRANSIENT", "DEMO_HELD")),
]


def run_step(step: Step) -> tuple[bool, str]:
    proc = subprocess.run(step.command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                          encoding="utf-8", errors="replace")
    return proc.returncode == 0 and all(marker in proc.stdout for marker in step.markers), proc.stdout


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8") if hasattr(sys.stdout, "reconfigure") else None
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    log, summary, failed = [f"Commit: {commit}"], [], 0
    for step in STEPS:
        print(f">>> {step.name}", flush=True)
        passed, output = run_step(step)
        failed += not passed
        shown = [line.strip() for line in output.splitlines() if step.show and line.strip().startswith(step.show)]
        log += [f"=== {step.name} ===", output]
        summary += [f"[{'PASS' if passed else 'FAIL'}] {step.name}"] + [f"       {line}" for line in dict.fromkeys(shown)]
    for name, path in REPORTS:
        failed += not path.is_file()
        summary.append(f"[{'PASS' if path.is_file() else 'FAIL'}] {name}: {path}")
    summary.append(f"DEMO_{'FAIL' if failed else 'PASS'} failed={failed}")
    LOG.parent.mkdir(parents=True, exist_ok=True)
    LOG.write_text("\n".join(log + ["=== SUMMARY ==="] + summary) + "\n", encoding="utf-8")
    print("\n" + "\n".join(summary))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
