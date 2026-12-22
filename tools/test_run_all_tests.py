#!/usr/bin/env python3
# test_run_all_tests.py
# Unit test for how run_all_tests.py starts the Verilator gates on Windows and on Linux.

import sys
from pathlib import Path, PureWindowsPath

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from run_all_tests import gates_command  # noqa: E402


def test_linux_runs_the_script_directly():
    assert gates_command(Path("/home/ci/repo"), "linux") == ["bash", str(Path("/home/ci/repo/tools/gates/run_phase3_gates.sh")), "all"]


def test_windows_goes_through_wsl_from_any_folder():
    got = gates_command(PureWindowsPath(r"E:\work\repo"), "win32")
    assert got == ["wsl", "-d", "Ubuntu", "--", "bash", "/mnt/e/work/repo/tools/gates/run_phase3_gates.sh", "all"]
