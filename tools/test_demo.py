#!/usr/bin/env python3
# test_demo.py
# Unit tests for demo.py: a step passes only when its command succeeds and prints every expected marker.

import sys
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
import demo  # noqa: E402

PY = [sys.executable, "-c"]


def test_step_needs_exit_zero_and_every_marker():
    assert demo.run_step(demo.Step("ok", PY + ["print('A'); print('B')"], ("A", "B")))[0]
    assert not demo.run_step(demo.Step("marker", PY + ["print('A')"], ("A", "B")))[0]
    assert not demo.run_step(demo.Step("rc", PY + ["import sys; print('A'); sys.exit(3)"], ("A",)))[0]


def test_failed_step_makes_the_demo_fail(tmp_path, monkeypatch):
    monkeypatch.setattr(demo, "LOG", tmp_path / "demo.log")
    monkeypatch.setattr(demo, "REPORTS", ())
    monkeypatch.setattr(demo, "STEPS", [demo.Step("bad", PY + ["print('A')"], ("B",)), demo.Step("ok", PY + ["print('A')"], ("A",))])
    assert demo.main() == 1
    assert "DEMO_FAIL" in demo.LOG.read_text(encoding="utf-8")
    monkeypatch.setattr(demo, "STEPS", [demo.Step("ok", PY + ["print('A')"], ("A",))])
    assert demo.main() == 0


def test_missing_report_makes_the_demo_fail(tmp_path, monkeypatch):
    monkeypatch.setattr(demo, "LOG", tmp_path / "demo.log")
    monkeypatch.setattr(demo, "STEPS", [])
    monkeypatch.setattr(demo, "REPORTS", (("FMEDA", tmp_path / "none.md"),))
    assert demo.main() == 1


def test_linux_steps_run_in_the_current_shell():
    assert demo.linux_shell("bash x.sh", PurePosixPath("/home/ci/repo"), "linux") == ["bash", "-c", "cd '/home/ci/repo' && bash x.sh"]
