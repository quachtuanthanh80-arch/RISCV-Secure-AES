"""
PyUVM Test Suite for Secure MAC.
Executes CornerCase and Constrained Random Sequences, monitors coverage,
and verifies mathematical assertions against MacGoldenModel.
"""

import json
import os
import sys
from pathlib import Path
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer
from pyuvm import ConfigDB, uvm_root

# Ensure repository root is on sys.path
repo_root = Path(__file__).resolve().parent.parent.parent.parent
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

from tb.uvm.common.base_test import UvmBaseTest
from tb.uvm.common.result_logger import get_git_commit_hash, log_uvm_result
from tb.uvm.envs.mac_env import MacEnv
from tb.uvm.sequences.mac_sequences import MacCornerCaseSeq, MacRandomSeq


class MacRandomTest(UvmBaseTest):
    """PyUVM test running corner cases and constrained random transactions."""

    def __init__(self, name="MacRandomTest", parent=None):
        super().__init__(name, parent)
        self.env = None
        self.dut = None

    def build_phase(self):
        super().build_phase()
        self.dut = ConfigDB().get(self, "", "DUT")
        self.env = MacEnv.create("env", self)

    async def run_phase(self):
        self.raise_objection()
        self.logger.info(f"Starting MacRandomTest with Seed={self.seed}")

        # 1. Execute deterministic corner-case sequence
        corner_seq = MacCornerCaseSeq("corner_seq")
        await corner_seq.start(self.env.mac_agent.sequencer)

        # 2. Execute constrained random sequence
        rand_seq = MacRandomSeq("rand_seq", num_items=50, seed=self.seed)
        await rand_seq.start(self.env.mac_agent.sequencer)

        # 3. Allow pipeline to drain (secure_mac latency is 4 clock cycles)
        for _ in range(15):
            await RisingEdge(self.dut.clk)

        self.logger.info("Sequences finished, draining complete.")
        self.drop_objection()


@cocotb.test()
async def run_mac_uvm_test(dut):
    """Cocotb entry point executing PyUVM MacRandomTest."""
    # 1. Start simulation clock
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    # 2. Register DUT in ConfigDB
    ConfigDB().set(None, "*", "DUT", dut)

    # 3. Resolve seed
    seed = int(os.environ.get("UVM_SEED", "42"))
    ConfigDB().set(None, "*", "TEST_SEED", seed)

    # 4. Run PyUVM Test
    test_failed = False
    err_msg = None
    try:
        await uvm_root().run_test(MacRandomTest, keep_singletons=True)
    except Exception as e:
        test_failed = True
        err_msg = str(e)
        dut._log.error(f"[UVM_FAIL] Test failed with seed={seed}: {err_msg}")
        raise e
    finally:
        # Extract coverage summary
        coverage_summary = {}
        try:
            root = uvm_root()
            test_top = getattr(root, "uvm_test_top", None)
            if test_top and hasattr(test_top, "env") and hasattr(test_top.env, "scoreboard"):
                coverage_summary = test_top.env.scoreboard.coverage.get_summary()
        except Exception:
            pass

        # Save individual run seed JSON
        result_dir = repo_root / "sim_build" / "uvm"
        result_dir.mkdir(parents=True, exist_ok=True)
        seed_result_file = result_dir / f"run_seed_{seed}.json"

        log_uvm_result(
            output_path=seed_result_file,
            env_name="mac",
            test_name="MacRandomTest",
            seed=seed,
            passed=(not test_failed),
            coverage_data=coverage_summary,
            error_msg=err_msg
        )
