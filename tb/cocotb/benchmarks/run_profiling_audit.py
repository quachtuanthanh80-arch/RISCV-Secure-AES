"""
Runner script for Adversarial Profiling Audit.
"""
import sys
from pathlib import Path
from cocotb_tools.runner import Icarus
import subprocess

class IcarusTolerant(Icarus):
    def _execute(self, cmds, cwd=None):
        for cmd in cmds:
            proc = subprocess.run(cmd, cwd=cwd, env=self.env, capture_output=True, text=True)
            if proc.stdout:
                print(proc.stdout)
            if proc.stderr:
                print(proc.stderr, file=sys.stderr)
            if proc.returncode != 0:
                has_real_error = any(
                    'error:' in line.lower() and 'sorry:' not in line.lower()
                    for line in (proc.stderr or "").split('\n')
                )
                vvp_path = cwd / "sim.vvp" if cwd else None
                if has_real_error or (vvp_path and not vvp_path.exists()):
                    raise subprocess.CalledProcessError(proc.returncode, cmd, output=proc.stdout, stderr=proc.stderr)

def main():
    test_dir = Path(__file__).resolve().parent
    root_dir = test_dir.parent.parent.parent
    sim_build = test_dir / "sim_build_embench"

    sources = [
        root_dir / "rtl" / "cpu" / "alu.sv",
        root_dir / "rtl" / "cpu" / "branch_cmp.sv",
        root_dir / "rtl" / "cpu" / "control_unit.sv",
        root_dir / "rtl" / "cpu" / "hazard_unit.sv",
        root_dir / "rtl" / "cpu" / "hazard_unit_sva.sv",
        root_dir / "rtl" / "cpu" / "imem.sv",
        root_dir / "rtl" / "cpu" / "dmem.sv",
        root_dir / "rtl" / "cpu" / "dmem_axi.v",
        root_dir / "rtl" / "cpu" / "instruction_decoder.sv",
        root_dir / "rtl" / "cpu" / "pipe_if_id.sv",
        root_dir / "rtl" / "cpu" / "pipe_id_ex.sv",
        root_dir / "rtl" / "cpu" / "pipe_ex_mem.sv",
        root_dir / "rtl" / "cpu" / "pipe_mem_wb.sv",
        root_dir / "rtl" / "cpu" / "regfile.sv",
        root_dir / "rtl" / "cpu" / "riscv_cpu.sv",
        root_dir / "rtl" / "bus" / "cpu_to_axi_master_sva.sv",
        root_dir / "rtl" / "bus" / "cpu_to_axi_master.v",
        root_dir / "rtl" / "bus" / "axi_interconnect_sva.sv",
        root_dir / "rtl" / "bus" / "axi_interconnect_1m2s.v",
        root_dir / "rtl" / "mac" / "secure_mac_sva.sv",
        root_dir / "rtl" / "mac" / "ewma_tracker_sva.sv",
        root_dir / "rtl" / "mac" / "ewma_tracker.sv",
        root_dir / "rtl" / "mac" / "secure_mac.v",
        root_dir / "rtl" / "mac" / "secure_mac_axi_sva.sv",
        root_dir / "rtl" / "mac" / "secure_mac_axi.v",
        root_dir / "rtl" / "top" / "top_module_axi.v",
    ]

    runner = IcarusTolerant()
    runner.build(
        sources=sources,
        hdl_toplevel="top_module_axi",
        build_dir=sim_build,
        build_args=["-g2012"],
        waves=False,
        always=False,
    )
    runner.test(
        hdl_toplevel="top_module_axi",
        test_module="test_adversarial_profiling_audit",
        test_dir=test_dir,
        build_dir=sim_build,
        waves=False,
    )

if __name__ == "__main__":
    main()
