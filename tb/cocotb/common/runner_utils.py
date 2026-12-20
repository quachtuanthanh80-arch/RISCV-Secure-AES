"""
Runner utilities and gates for Cocotb testbenches.
Provides standardized result checking, cleanup, and error-tolerant execution for Icarus Verilog.
"""

import os
import sys
import subprocess
from pathlib import Path
from cocotb_tools.runner import get_results, Icarus, get_runner


def waves_enabled() -> bool:
    """Returns True only when WAVES=1 is explicitly set (default False for fast regression)."""
    return os.environ.get("WAVES", "0").strip() == "1"


def get_simulator_runner():
    """Returns Cocotb simulator runner selected by SIM env var ('icarus' default or 'verilator')."""
    sim = os.environ.get("SIM", "icarus").strip().lower()
    if sim == "verilator":
        return VerilatorTolerant()
    return IcarusTolerant()


class VerilatorTolerant:
    """Wrapper around cocotb Verilator runner adding rtl/include and clean warning flags."""

    def __init__(self):
        self._runner = get_runner("verilator")

    def build(self, *args, includes=None, build_args=None, **kwargs):
        root_dir = Path(__file__).resolve().parent.parent.parent.parent
        inc_dir = root_dir / "rtl" / "include"
        if includes is None:
            includes = [inc_dir]
        elif inc_dir not in includes and str(inc_dir) not in [str(p) for p in includes]:
            includes = list(includes) + [inc_dir]
        v_flags = [
            "--timing",
            "--assert",
            "-Wno-WIDTHTRUNC",
            "-Wno-WIDTHEXPAND",
            "-Wno-UNUSEDSIGNAL",
            "-Wno-DECLFILENAME",
            "-Wno-PINCONNECTEMPTY",
        ]
        merged = list(v_flags)
        for a in (build_args or []):
            if a != "-g2012" and a not in merged:
                merged.append(a)
        return self._runner.build(*args, includes=includes, build_args=merged, **kwargs)

    def test(self, *args, **kwargs):
        return self._runner.test(*args, **kwargs)


def clean_results_xml(results_xml):
    """
    Removes existing results XML file to prevent reading stale results
    from previous crashed runs.
    """
    if results_xml is None:
        return
    path = Path(results_xml)
    if path.is_dir():
        path = path / "results.xml"
    if path.exists():
        try:
            path.unlink()
        except OSError as e:
            print(f"[RUNNER_UTILS] Warning: Could not remove old {path}: {e}", file=sys.stderr)


def exit_on_results(results_xml, min_tests=1):
    """
    Evaluates cocotb results.xml and terminates with exit code 1 if failed, missing,
    or fewer than min_tests executed.
    Returns (total, failed) on pass.
    """
    if results_xml is None:
        print("[GATE FAIL] results_xml parameter is None", file=sys.stderr)
        sys.exit(1)

    path = Path(results_xml)
    if path.is_dir():
        path = path / "results.xml"

    if not path.exists():
        print(f"[GATE FAIL] results.xml not found at {path} (simulation crashed or produced no results)", file=sys.stderr)
        sys.exit(1)

    try:
        total, failed = get_results(path)
    except Exception as e:
        print(f"[GATE FAIL] Failed to parse results XML at {path}: {e}", file=sys.stderr)
        sys.exit(1)

    if failed > 0:
        print(f"[GATE FAIL] {path}: {failed} of {total} tests failed!", file=sys.stderr)
        sys.exit(1)

    if total < min_tests:
        print(f"[GATE FAIL] {path}: only {total} tests ran, expected at least {min_tests}!", file=sys.stderr)
        sys.exit(1)

    print(f"[GATE PASS] {path}: All {total} tests passed (min required: {min_tests}).")
    return total, failed


class IcarusTolerant(Icarus):
    """
    Icarus runner that tolerates warnings only during compilation (iverilog),
    never during simulation execution (vvp).
    Automatically includes rtl/include in compilation includes.
    """

    def build(self, *args, includes=None, **kwargs):
        root_dir = Path(__file__).resolve().parent.parent.parent.parent  # D:/NCKH
        inc_dir = root_dir / "rtl" / "include"
        if includes is None:
            includes = [inc_dir]
        elif inc_dir not in includes and str(inc_dir) not in [str(p) for p in includes]:
            includes = list(includes) + [inc_dir]
        return super().build(*args, includes=includes, **kwargs)

    def _execute(self, cmds, cwd=None):
        for cmd in cmds:
            self.log.info(
                "Running command %s in directory %s",
                " ".join(f"'{c}'" if " " in str(c) else str(c) for c in cmd),
                cwd,
            )
            proc = subprocess.run(
                cmd,
                cwd=cwd,
                env=self.env,
                capture_output=True,
                text=True,
            )
            if proc.stdout:
                print(proc.stdout)
            if proc.stderr:
                print(proc.stderr, file=sys.stderr)

            if proc.returncode != 0:
                cmd_name = Path(cmd[0]).name.lower() if cmd else ""
                is_compile = "iverilog" in cmd_name

                if is_compile:
                    has_real_error = any(
                        'error:' in line.lower() and 'sorry:' not in line.lower()
                        for line in (proc.stderr or "").split('\n')
                    )
                    vvp_path = cwd / "sim.vvp" if cwd else None
                    if has_real_error or (vvp_path and not vvp_path.exists()):
                        raise subprocess.CalledProcessError(
                            proc.returncode, cmd,
                            output=proc.stdout, stderr=proc.stderr
                        )
                    else:
                        self.log.warning(
                            "iverilog returned exit code %d but only warnings found, continuing...",
                            proc.returncode
                        )
                else:
                    # Simulation (vvp) or runtime failure - DO NOT SWALLOW
                    raise subprocess.CalledProcessError(
                        proc.returncode, cmd,
                        output=proc.stdout, stderr=proc.stderr
                    )
