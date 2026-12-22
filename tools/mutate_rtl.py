#!/usr/bin/env python3
"""
Mutation testing for riscv-secure-aes: measures how many injected RTL defects the test suites catch.
Targets: hazard unit, CPU load/store path and ALU (Icarus testbenches), AES-256 IP (Verilator Gate 2 + Gate 3 in WSL on a private
copy of rtl/, CFG_MODE=1) and the CPU-to-AXI master bridge. Exit 1 if a mutant cannot be applied or the kill
rate is below 90%.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
MUT_BUILD_DIR = REPO_ROOT / "sim_build" / "mutants"

# ==============================================================================
# 1. Testbench Template Sources
# ==============================================================================

TB_ALU_SV = """`timescale 1ns/1ps
module tb_alu;
    logic [3:0] alu_op;
    logic [31:0] a, b, result;
    logic zero, carry;

    alu dut (.*);

    initial begin
        // 1. ADD test
        alu_op = 4'b0000; a = 32'd15; b = 32'd25; #1;
        if (result !== 32'd40) begin
            $display("[FAIL] ADD mismatch: expected 40, got %d", result);
            $fatal(1);
        end

        // 2. SLT test
        alu_op = 4'b1000; a = -32'd5; b = 32'd10; #1;
        if (result !== 32'd1) begin
            $display("[FAIL] SLT mismatch: expected 1, got %d", result);
            $fatal(1);
        end

        // 3. SLTU test
        alu_op = 4'b1001; a = 32'd5; b = 32'd10; #1;
        if (result !== 32'd1) begin
            $display("[FAIL] SLTU mismatch: expected 1, got %d", result);
            $fatal(1);
        end

        // 4. SLL test
        alu_op = 4'b0101; a = 32'd1; b = 32'd4; #1;
        if (result !== 32'd16) begin
            $display("[FAIL] SLL mismatch: expected 16, got %d", result);
            $fatal(1);
        end

        // 5. XOR test
        alu_op = 4'b0100; a = 32'hAAAA_5555; b = 32'hFFFF_0000; #1;
        if (result !== 32'h5555_5555) begin
            $display("[FAIL] XOR mismatch: expected 0x55555555, got %h", result);
            $fatal(1);
        end

        $display("[PASS] All ALU checks passed!");
        $finish(0);
    end
endmodule
"""

TB_BRIDGE_SV = """`timescale 1ns/1ps
// Registered cpu_to_axi_master against an AXI4-Lite slave model with a delayed WREADY and registered B/R responses.
module tb_bridge;
    logic clk, rst_n;
    logic [31:0] mem_addr, mem_wdata, mem_rdata;
    logic [3:0]  mem_wstrb, cap_wstrb;
    logic mem_write, mem_valid, mem_ready;
    logic [31:0] m_axi_awaddr, m_axi_wdata, m_axi_araddr, m_axi_rdata;
    logic [2:0]  m_axi_awprot, m_axi_arprot;
    logic [3:0]  m_axi_wstrb;
    logic m_axi_awvalid, m_axi_awready;
    logic m_axi_wvalid, m_axi_wready;
    logic [1:0] m_axi_bresp, m_axi_rresp;
    logic m_axi_bvalid, m_axi_bready;
    logic m_axi_arvalid, m_axi_arready;
    logic m_axi_rvalid, m_axi_rready;

    cpu_to_axi_master dut (.*);

    initial begin
        clk = 0;
        forever #5 clk = ~clk;
    end

    // Slave model: AWREADY/ARREADY always high, WREADY after a 2-cycle stall, B/R one cycle after capture.
    logic [31:0] cap_awaddr, cap_wdata, cap_araddr;
    logic aw_cap, w_cap, ar_cap;
    logic [1:0] w_stall;
    assign m_axi_awready = 1'b1;
    assign m_axi_arready = 1'b1;
    assign m_axi_wready  = (w_stall == 2'd2);
    assign m_axi_bresp   = 2'b00;
    assign m_axi_rresp   = 2'b00;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            aw_cap <= 0; w_cap <= 0; ar_cap <= 0; w_stall <= 0;
            m_axi_bvalid <= 0; m_axi_rvalid <= 0; m_axi_rdata <= 0;
            cap_awaddr <= 0; cap_wdata <= 0; cap_araddr <= 0;
        end else begin
            w_stall <= (m_axi_wvalid && !w_cap && w_stall != 2'd2) ? w_stall + 2'd1 : (m_axi_wvalid ? w_stall : 2'd0);
            if (m_axi_awvalid && m_axi_awready) begin aw_cap <= 1; cap_awaddr <= m_axi_awaddr; end
            if (m_axi_wvalid && m_axi_wready)   begin w_cap  <= 1; cap_wdata  <= m_axi_wdata; cap_wstrb <= m_axi_wstrb; end
            if (aw_cap && w_cap && !m_axi_bvalid) m_axi_bvalid <= 1;
            if (m_axi_bvalid && m_axi_bready) begin m_axi_bvalid <= 0; aw_cap <= 0; w_cap <= 0; end
            if (m_axi_arvalid && m_axi_arready) begin ar_cap <= 1; cap_araddr <= m_axi_araddr; end
            if (ar_cap && !m_axi_rvalid) begin m_axi_rvalid <= 1; m_axi_rdata <= cap_araddr ^ 32'hA5A5_0000; end
            if (m_axi_rvalid && m_axi_rready) begin m_axi_rvalid <= 0; ar_cap <= 0; end
        end
    end

    task automatic wait_ready(input string what);
        int n;
        n = 0;
        while (mem_ready !== 1'b1) begin
            @(posedge clk); #1;
            n++;
            if (n > 50) begin
                $display("[FAIL] %s: mem_ready not asserted within 50 cycles", what);
                $fatal(1);
            end
        end
    endtask

    initial begin
        rst_n = 0; mem_valid = 0; mem_write = 0; mem_addr = 0; mem_wdata = 0; mem_wstrb = 0;
        repeat (3) @(posedge clk);
        rst_n = 1;
        @(posedge clk); #1;

        mem_addr = 32'h0000_1000; mem_wdata = 32'h0000_1234; mem_wstrb = 4'b0011; mem_write = 1; mem_valid = 1;
        wait_ready("write");
        if (cap_awaddr !== 32'h0000_1000 || cap_wdata !== 32'h0000_1234 || cap_wstrb !== 4'b0011) begin
            $display("[FAIL] write payload: awaddr=%h wdata=%h wstrb=%b", cap_awaddr, cap_wdata, cap_wstrb);
            $fatal(1);
        end
        // The CPU holds the request across the edge that samples mem_ready (cpu_to_axi_master_sva stability rule)
        @(posedge clk); #1;
        mem_valid = 0;
        repeat (2) @(posedge clk); #1;

        mem_addr = 32'h0000_2004; mem_write = 0; mem_valid = 1;
        wait_ready("read");
        if (mem_rdata !== (32'h0000_2004 ^ 32'hA5A5_0000)) begin
            $display("[FAIL] read data: got %h", mem_rdata);
            $fatal(1);
        end
        @(posedge clk); #1;
        mem_valid = 0;
        repeat (2) @(posedge clk); #1;

        $display("[PASS] All Bridge checks passed!");
        $finish(0);
    end
endmodule
"""

def run_iverilog_test(src_files: List[Path], top_name: str, build_dir: Path) -> bool:
    """Compiles and runs a Verilog simulation with iverilog/vvp. Returns True if test passes, False on fail."""
    vvp_file = build_dir / f"{top_name}.vvp"
    cmd_compile = ["iverilog", "-g2012", "-o", str(vvp_file), "-s", top_name] + [str(f) for f in src_files]

    r_comp = subprocess.run(cmd_compile, cwd=build_dir, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r_comp.returncode != 0:
        # Compilation failure due to mutation is considered a caught mutant!
        return False

    cmd_run = ["vvp", str(vvp_file)]
    r_run = subprocess.run(cmd_run, cwd=build_dir, capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = r_run.stdout + ("\n" + r_run.stderr if r_run.stderr else "")

    if r_run.returncode != 0 or "[FAIL]" in out or "ERROR:" in out or "$fatal" in out:
        return False

    return True


def test_hazard_unit_mutants(mut_dir: Path) -> List[Tuple[str, str, bool, str]]:
    """Runs hazard unit mutation testing via redteam fuzz suite."""
    results = []
    cpu_dir = REPO_ROOT / "tb" / "redteam" / "cpu"
    sys.path.insert(0, str(cpu_dir))

    try:
        from asm import J, NOP
        from fuzz import gen, model
    except ImportError:
        print("[WARN] Could not import fuzz model from tb/redteam/cpu", file=sys.stderr)
        return results

    src_path = REPO_ROOT / "rtl" / "cpu" / "hazard_unit.sv"
    src = src_path.read_text(encoding="utf-8").replace("\r\n", "\n")

    muts = {
        "HZ_M1": (
            "drop load-use stall",
            "end else if (load_use_hazard || branch_raw_hazard) begin",
            "end else if (branch_raw_hazard) begin",
        ),
        "HZ_M2": (
            "rs2 x0 forwarding from MEM allowed",
            "if (RegWrite_MEM && (rd_addr_MEM != 5'd0) && (rd_addr_MEM == rs2_addr_EX)) begin",
            "if (RegWrite_MEM && (rd_addr_MEM == rs2_addr_EX)) begin",
        ),
        "HZ_M3": (
            "rs1 WB forward ignores x0 check",
            "end else if (RegWrite_WB && (rd_addr_WB != 5'd0) && (rd_addr_WB == rs1_addr_EX)) begin",
            "end else if (RegWrite_WB && (rd_addr_WB == rs1_addr_EX)) begin",
        ),
        "HZ_M4": (
            "WB beats MEM for rs2 (priority swap)",
            "if (RegWrite_MEM && (rd_addr_MEM != 5'd0) && (rd_addr_MEM == rs2_addr_EX)) begin\n            forwardB_EX = 2'b10;\n        end else if (RegWrite_WB && (rd_addr_WB != 5'd0) && (rd_addr_WB == rs2_addr_EX)) begin\n            forwardB_EX = 2'b01;",
            "if (RegWrite_WB && (rd_addr_WB != 5'd0) && (rd_addr_WB == rs2_addr_EX)) begin\n            forwardB_EX = 2'b01;\n        end else if (RegWrite_MEM && (rd_addr_MEM != 5'd0) && (rd_addr_MEM == rs2_addr_EX)) begin\n            forwardB_EX = 2'b10;",
        ),
        "HZ_M5": (
            "load-use stall w/o flush_EX (no bubble)",
            "            stall_IF = 1'b1;\n            stall_ID = 1'b1;\n            flush_EX = 1'b1;\n        end else if (Branch_ID",
            "            stall_IF = 1'b1;\n            stall_ID = 1'b1;\n        end else if (Branch_ID",
        ),
        "HZ_M6": (
            "no flush on jump",
            "end else if (jump_ID) begin",
            "end else if (1'b0) begin",
        ),
        "HZ_M7": (
            "load-use only checks rs1",
            "((rd_addr_EX == rs1_addr_ID) || (rd_addr_EX == rs2_addr_ID))",
            "(rd_addr_EX == rs1_addr_ID)",
        ),
    }

    R = REPO_ROOT / "rtl" / "cpu"
    files = [
        str(R / f) for f in [
            "alu.sv", "branch_cmp.sv", "control_unit.sv", "hazard_unit_sva.sv",
            "imem.sv", "instruction_decoder.sv", "pipe_if_id.sv", "pipe_id_ex.sv",
            "pipe_ex_mem.sv", "pipe_mem_wb.sv", "regfile.sv", "riscv_cpu.sv",
        ]
    ]

    def judge(hazard_src: str) -> Tuple[bool, str]:
        """Builds the redteam CPU testbench around one hazard_unit source and fuzzes it against the ISS."""
        mut_sv = mut_dir / "hazard_unit.sv"
        mut_sv.write_text(hazard_src, encoding="utf-8")

        vvp_file = mut_dir / "mut_cpu.vvp"
        cmd_compile = ["iverilog", "-g2012", "-I", str(REPO_ROOT / "rtl" / "include"), "-o", str(vvp_file),
                       "-s", "tb", str(cpu_dir / "tb.sv"), str(mut_sv)] + files
        r_comp = subprocess.run(cmd_compile, cwd=mut_dir, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r_comp.returncode != 0:
            return False, "Baseline failed: compile error (not a kill)"

        # Run 30 fuzz test seeds to verify detection
        caught = False
        reason = "Survived"
        for seed in range(30):
            prog, ops = gen(seed)
            words = {i: w for i, w in enumerate(prog)}
            words[len(prog)] = J(0, 0)
            hex_file = mut_dir / "prog.hex"
            with open(hex_file, "w") as f:
                f.write("\n".join("%08x" % (w & 0xFFFFFFFF) for w in [words.get(i, NOP) for i in range(64)]) + "\n")

            r_run = subprocess.run(["vvp", str(vvp_file), f"+NCYC={len(prog)*5+40}"], cwd=mut_dir, capture_output=True, text=True, encoding="utf-8", errors="replace")
            combined_out = r_run.stdout + "\n" + r_run.stderr
            if "SVA-HAZARD FAIL" in combined_out or "SVA-FAIL" in combined_out or "SVA_FAIL" in combined_out:
                caught = True
                reason = "Caught by SVA"
                break

            # Compare golden model
            mr, mm = model(prog, ops)
            sr = [0] * 32
            for line in r_run.stdout.splitlines():
                if line.startswith("x") and "=" in line and line[1].isdigit():
                    k, v = line.split("=")
                    sr[int(k[1:])] = int(v, 16)
            if any(mr[k] != sr[k] for k in range(1, 32)):
                caught = True
                reason = "Caught by Fuzz ISS Mismatch"
                break

        return caught, reason

    # The unmutated design must pass the same judge, otherwise every kill below would be vacuous.
    base_caught, base_reason = judge(src)
    if base_caught or base_reason != "Survived":
        return [("HZ_BASE", "hazard_unit: unmutated baseline", False, f"Baseline failed: {base_reason}")]

    for mid, (desc, tgt, rep) in muts.items():
        if tgt not in src:
            results.append((mid, f"hazard_unit: {desc}", False, "Target string not matched"))
            continue
        caught, reason = judge(src.replace(tgt, rep))
        results.append((mid, f"hazard_unit: {desc}", caught, reason))

    return results


LSU_MUTANTS = [
    # (id, description, target, replacement), all in rtl/cpu/riscv_cpu.sv
    ("LSU_M1", "store strobes fixed to all ones", "MemWrite_MEM ? store_strb : 4'b0000;", "4'b1111;"),
    ("LSU_M2", "LB not sign extended", "{{24{load_byte[7]}}, load_byte};", "{24'd0, load_byte};"),
    ("LSU_M3", "load byte lane not selected", "ALUResult_MEM[1] ? mem_rdata[31:16] : mem_rdata[15:0];", "mem_rdata[15:0];"),
    ("LSU_M4", "JALR keeps target bit 0", "{PCTarget_ID[31:2], 2'b00};", "PCTarget_ID;"),
    ("LSU_M5", "misaligned store still reaches MEM", "(MemWrite_EX && !sync_trap_fire);", "MemWrite_EX;"),
    ("LSU_M6", "mepc of a load/store trap points to ID",
     "csr_mepc       <= PC_EX;\n                csr_mcause     <= MemRead_EX", "csr_mepc       <= PC_ID;\n                csr_mcause     <= MemRead_EX"),
    ("LSU_M7", "misaligned jump target not trapped", "(jump_redirect && PCTarget_ID[1]);", "1'b0;"),
    ("LSU_M8", "trap redirect lost under a load-use stall",
     "(Branch_ID && !trap_pending)) && !sync_trap_fire) ? PC_IF", "(Branch_ID && !trap_pending))) ? PC_IF"),
    ("LSU_M9", "CSR written from an operand with a parity error", "is_csr_op && !regfile_ecc_fault && !stall_data", "is_csr_op && !stall_data"),
    ("LSU_M10", "regfile parity error never traps", "ecc_fault_EX : regfile_ecc_fault;", "ecc_fault_EX : 1'b0;"),
    ("LSU_M11", "instruction with a parity error still writes back", "(RegWrite_EX && !sync_trap_fire);", "(RegWrite_EX && !ls_trap_fire);"),
    ("LSU_M13", "not-taken branch skips its bubble in the fetch path", "stall_data || (Branch_ID && !trap_pending)", "stall_data"),
    ("LSU_M14", "jump in ID overrides a trap taken from EX", "jump_redirect && !pc_forced && !stall_data;", "jump_redirect && !stall_data;"),
    ("LSU_M12", "store with a parity error still reaches MEM", "(MemWrite_EX && !sync_trap_fire);", "(MemWrite_EX && !ls_trap_fire);"),
]


def test_lsu_mutants(mut_dir: Path) -> List[Tuple[str, str, bool, str]]:
    """Runs the redteam sub-word, JALR, misaligned-trap and parity-trap checks against mutants of riscv_cpu.sv."""
    sys.path.insert(0, str(REPO_ROOT / "tb" / "redteam"))
    import run_redteam as rt

    checks = [("cpu_07", rt.check_cpu_07_subword_mem), ("cpu_08", rt.check_cpu_08_jalr_bit0),
              ("cpu_18_mem", rt.check_cpu_18_mem_misaligned), ("cpu_18_jump", rt.check_cpu_18_jump_misaligned),
              ("cpu_ecc", rt.check_cpu_ecc_trap_precise), ("cpu_branch_ct", rt.check_cpu_branch_constant_time)]
    src = (REPO_ROOT / "rtl" / "cpu" / "riscv_cpu.sv").read_text(encoding="utf-8").replace("\r\n", "\n")
    mut_cpu = mut_dir / "riscv_cpu.sv"
    default_vvp = rt.asm.SIM_VVP

    def judge(cpu_src: str) -> Tuple[bool, str]:
        mut_cpu.write_text(cpu_src, encoding="utf-8")
        rt.asm._compiled = False
        try:
            rt.asm.ensure_compiled()
        except RuntimeError:
            return False, "Baseline failed: compile error (not a kill)"
        for name, check in checks:
            if not check()[0]:
                return True, f"Caught by redteam {name}"
        return False, "Survived"

    results = []
    rt.asm.RTL_OVERRIDES["riscv_cpu.sv"] = mut_cpu
    rt.asm.SIM_VVP = mut_dir / "mut_lsu.vvp"
    try:
        base_caught, base_reason = judge(src)
        if base_caught or base_reason != "Survived":
            return [("LSU_BASE", "riscv_cpu: unmutated baseline", False, f"Baseline failed: {base_reason}")]
        for mid, desc, tgt, rep in LSU_MUTANTS:
            if src.count(tgt) != 1:
                results.append((mid, f"riscv_cpu: {desc}", False, f"Target string matched {src.count(tgt)} times"))
                continue
            caught, reason = judge(src.replace(tgt, rep))
            results.append((mid, f"riscv_cpu: {desc}", caught, reason))
    finally:
        rt.asm.RTL_OVERRIDES.clear()
        rt.asm.SIM_VVP = default_vvp
        rt.asm._compiled = False
    return results


def test_alu_mutants(mut_dir: Path) -> List[Tuple[str, str, bool, str]]:
    results = []
    src_path = REPO_ROOT / "rtl" / "cpu" / "alu.sv"
    src = src_path.read_text(encoding="utf-8").replace("\r\n", "\n")

    tb_path = mut_dir / "tb_alu.sv"
    tb_path.write_text(TB_ALU_SV, encoding="utf-8")

    muts = {
        "ALU_M1": (
            "ADD swapped with SUB",
            "4'b0000: result = sum_result[31:0];",
            "4'b0000: result = a - b;",
        ),
        "ALU_M2": (
            "SLT condition inverted",
            "4'b1000: result = ($signed(a) < $signed(b)) ? 32'd1 : 32'd0;",
            "4'b1000: result = ($signed(a) > $signed(b)) ? 32'd1 : 32'd0;",
        ),
        "ALU_M3": (
            "SLTU condition inverted",
            "4'b1001: result = (a < b) ? 32'd1 : 32'd0;",
            "4'b1001: result = (a >= b) ? 32'd1 : 32'd0;",
        ),
        "ALU_M4": (
            "SLL swapped with SRL",
            "4'b0101: result = a << b[4:0];",
            "4'b0101: result = a >> b[4:0];",
        ),
        "ALU_M5": (
            "XOR changed to OR",
            "4'b0100: result = a ^ b;",
            "4'b0100: result = a | b;",
        ),
    }

    base_alu = mut_dir / "alu.sv"
    base_alu.write_text(src, encoding="utf-8")
    if not run_iverilog_test([base_alu, tb_path], "tb_alu", mut_dir):
        return [("ALU_BASE", "alu: unmutated baseline", False, "Baseline failed: tb_alu")]

    for mid, (desc, tgt, rep) in muts.items():
        if tgt not in src:
            results.append((mid, f"alu: {desc}", False, "Target string not matched"))
            continue

        mut_alu = mut_dir / "alu.sv"
        mut_alu.write_text(src.replace(tgt, rep), encoding="utf-8")

        passed = run_iverilog_test([mut_alu, tb_path], "tb_alu", mut_dir)
        caught = not passed
        results.append((mid, f"alu: {desc}", caught, "Caught by ALU assertion" if caught else "Survived"))

    return results


AES_MUTANTS = [
    # (id, rtl file, description, target, replacement)
    ("AES_M1", "rtl/aes/aes256_core.sv", "Wrong round count (13 rounds)",
     "if (round_cnt_q == 4'd13) begin", "if (round_cnt_q == 4'd12) begin"),
    ("AES_M2", "rtl/aes/aes256_core.sv", "Drop initial AddRoundKey whitening",
     "state_reg   <= din_in ^ key_in[255:128];", "state_reg   <= din_in;"),
    ("AES_M3", "rtl/aes/aes256_axi.sv", "KEY/DIN reads leak key_regs[0]",
     "8'h20, 8'h24, 8'h28, 8'h2C: rd_mux_data = 32'h0;", "8'h20, 8'h24, 8'h28, 8'h2C: rd_mux_data = key_regs[0];"),
    ("AES_M4", "rtl/aes/aes256_axi.sv", "DOUT0 readable while busy/alert",
     "8'h30: rd_mux_data = dout_readable ? dout_regs[0] : 32'h0;", "8'h30: rd_mux_data = dout_regs[0];"),
    ("AES_M5", "rtl/aes/aes256_axi.sv", "No write protection while BUSY/FAULT_ALERT",
     "wire any_busy_or_alert = core_busy || start_pulse_q || self_test_pulse_q || core_fault_alert;",
     "wire any_busy_or_alert = 1'b0;"),
    ("AES_M6", "rtl/aes/aes256_axi.sv", "CTRL.SW_ZEROIZE ignored",
     "                        sw_zeroize_pulse_q <= 1'b1;", "                        sw_zeroize_pulse_q <= 1'b0;"),
    ("AES_M7", "rtl/aes/aes256_core.sv", "Zeroization skips state_reg",
     "// 1-Cycle Synchronous Zeroization of all core secret registers\n                state_reg      <= 128'h0;\n",
     "// 1-Cycle Synchronous Zeroization of all core secret registers\n"),
    # Dropping only the [1:0] term of wr_aligned is an equivalent mutant: is_valid_reg_off() already rejects
    # every unaligned offset, so the write-response path itself is mutated instead.
    ("AES_M8", "rtl/aes/aes256_axi.sv", "Invalid write address returns OKAY",
     "bresp_q      <= wr_addr_ok ? AXI_RESP_OKAY : AXI_RESP_SLVERR;", "bresp_q      <= AXI_RESP_OKAY;"),
    ("AES_M9", "rtl/aes/aes256_core.sv", "Parity checker disabled (hardened_aes)",
     "assign parity_fault_raw = par_err_state || par_err_ks || par_err_in || par_err_dout;",
     "assign parity_fault_raw = 1'b0;"),
    ("AES_M10", "rtl/aes/aes256_axi.sv", "irq never asserted",
     "assign irq = core_fault_alert && irq_en_q;", "assign irq = 1'b0;"),
]


def _wsl_path(path: Path) -> str:
    drive, rest = str(path.resolve()).split(":", 1)
    return f"/mnt/{drive.lower()}{rest.replace(chr(92), '/')}"


def _run_aes_gates(work_root: Path) -> Tuple[bool, str]:
    """Build and run Gate 2 and Gate 3 (CFG_MODE=1) against the RTL copy under work_root; True if both pass.
    tb_aes256_gate3.cpp reads its golden corner vector from sim_build/phase3/gate2_vectors.txt (cwd-relative)."""
    repo = _wsl_path(REPO_ROOT)
    work = _wsl_path(work_root)
    script = f"""
set -u
cd '{work}'
mkdir -p sim_build/phase3
python3 '{repo}/tb/verilator/gen_fips197_vectors.py' sim_build/phase3/gate2_vectors.txt > /dev/null || exit 10
verilator --cc --exe --build -j 0 -Wall -DSYNTHESIS --public-flat-rw -GCFG_MODE=1 -CFLAGS '-DTEST_CFG_MODE=1' \\
  -f rtl/filelists/synth.f --top-module aes256_axi '{repo}/tb/verilator/tb_aes256_gate2.cpp' --Mdir obj_g2 > build_g2.log 2>&1 || exit 11
./obj_g2/Vaes256_axi sim_build/phase3/gate2_vectors.txt > run_g2.log 2>&1
grep -q 'TB_RESULT: GATE2_PASS' run_g2.log || exit 12
verilator --cc --exe --build -j 0 -Wall -DSYNTHESIS --public-flat-rw -GCFG_MODE=1 \\
  -CFLAGS '-DTEST_CFG_MODE=1 -DTEST_ENABLE_FI_DEMO=0' \\
  -f rtl/filelists/synth.f --top-module aes256_axi '{repo}/tb/verilator/tb_aes256_gate3.cpp' --Mdir obj_g3 > build_g3.log 2>&1 || exit 13
./obj_g3/Vaes256_axi > run_g3.log 2>&1
grep -q 'TB_RESULT: GATE3_AES256_PASS' run_g3.log || exit 14
exit 0
"""
    env = dict(os.environ, MSYS_NO_PATHCONV="1")
    proc = subprocess.run(["wsl", "-d", "Ubuntu", "--", "bash", "-c", script],
                          capture_output=True, text=True, env=env)
    stage = {0: "both gates passed", 10: "vector generation failed", 11: "Gate 2 build failed",
             12: "Gate 2 golden mismatch", 13: "Gate 3 build failed", 14: "Gate 3 check failed"}
    return proc.returncode == 0, stage.get(proc.returncode, f"exit {proc.returncode}")


def test_aes_mutants(mut_dir: Path) -> List[Tuple[str, str, bool, str]]:
    """Each mutant edits one RTL file in a private copy of rtl/ and is killed if Gate 2 or Gate 3 fails."""
    results = []
    base_root = mut_dir / "aes_baseline"
    if base_root.exists():
        shutil.rmtree(base_root)
    shutil.copytree(REPO_ROOT / "rtl", base_root / "rtl", ignore=shutil.ignore_patterns("graphify-out"))
    ok, note = _run_aes_gates(base_root)
    if not ok:
        print(f"  [ERROR] Unmutated AES RTL does not pass Gate 2/3 ({note}); mutants cannot be judged.")
        return [("AES_BASE", "aes: unmutated baseline", False, f"Baseline failed: {note}")]

    for mid, rel, desc, tgt, rep in AES_MUTANTS:
        src = (REPO_ROOT / rel).read_text(encoding="utf-8").replace("\r\n", "\n")
        if src.count(tgt) != 1:
            results.append((mid, f"aes: {desc}", False, f"Target string matched {src.count(tgt)} times"))
            continue
        work_root = mut_dir / f"aes_{mid}"
        if work_root.exists():
            shutil.rmtree(work_root)
        shutil.copytree(REPO_ROOT / "rtl", work_root / "rtl", ignore=shutil.ignore_patterns("graphify-out"))
        (work_root / rel).write_text(src.replace(tgt, rep), encoding="utf-8", newline="\n")
        passed, note = _run_aes_gates(work_root)
        caught = not passed
        print(f"  {mid}: {'KILLED' if caught else 'SURVIVED'} ({note})")
        results.append((mid, f"aes: {desc}", caught, note if caught else "Survived Gate 2 + Gate 3"))
    return results


def test_bridge_mutants(mut_dir: Path) -> List[Tuple[str, str, bool, str]]:
    results = []
    src_path = REPO_ROOT / "rtl" / "bus" / "cpu_to_axi_master.v"
    src = src_path.read_text(encoding="utf-8").replace("\r\n", "\n")

    tb_path = mut_dir / "tb_bridge.sv"
    tb_path.write_text(TB_BRIDGE_SV, encoding="utf-8")

    dep_files = [
        REPO_ROOT / "rtl" / "bus" / "cpu_to_axi_master_sva.sv",
    ]

    muts = {
        "BRG_M1": (
            "Drop AWVALID generation",
            "m_axi_awvalid <= 1'b1;",
            "m_axi_awvalid <= 1'b0;",
        ),
        "BRG_M2": (
            "Drop ARVALID generation",
            "m_axi_arvalid <= 1'b1;",
            "m_axi_arvalid <= 1'b0;",
        ),
        "BRG_M3": (
            "Never assert mem_ready after a write",
            "m_axi_bready <= 1'b0;\n                        mem_ready    <= 1'b1;",
            "m_axi_bready <= 1'b0;\n                        mem_ready    <= 1'b0;",
        ),
        "BRG_M4": (
            "Read data not captured",
            "mem_rdata    <= m_axi_rdata;",
            "mem_rdata    <= {C_M_AXI_DATA_WIDTH{1'b0}};",
        ),
        "BRG_M5": (
            "WSTRB fixed to all ones",
            "m_axi_wstrb   <= mem_wstrb;",
            "m_axi_wstrb   <= {(C_M_AXI_DATA_WIDTH/8){1'b1}};",
        ),
    }

    base_brg = mut_dir / "cpu_to_axi_master.v"
    base_brg.write_text(src, encoding="utf-8")
    if not run_iverilog_test([base_brg] + dep_files + [tb_path], "tb_bridge", mut_dir):
        return [("BRG_BASE", "bridge: unmutated baseline", False, "Baseline failed: tb_bridge")]

    for mid, (desc, tgt, rep) in muts.items():
        if src.count(tgt) != 1:
            results.append((mid, f"bridge: {desc}", False, f"Target string matched {src.count(tgt)} times"))
            continue

        mut_brg = mut_dir / "cpu_to_axi_master.v"
        mut_brg.write_text(src.replace(tgt, rep), encoding="utf-8")

        passed = run_iverilog_test([mut_brg] + dep_files + [tb_path], "tb_bridge", mut_dir)
        caught = not passed
        results.append((mid, f"bridge: {desc}", caught, "Caught by Bridge SVA / Handshake check" if caught else "Survived"))

    return results


def run_mutation_campaign() -> int:
    MUT_BUILD_DIR.mkdir(parents=True, exist_ok=True)

    print("=" * 80)
    print("      RTL MUTATION TESTING CAMPAIGN (T08 BASELINE MEASUREMENT)")
    print("=" * 80)
    print("Evaluating test suite kill rate across hazard unit, CPU load/store, ALU, AES-256 IP and CPU-to-AXI bridge...\n")

    all_results = []

    print("[1/5] Evaluating Hazard Unit Mutants (7 Mutants)...")
    hz_res = test_hazard_unit_mutants(MUT_BUILD_DIR)
    all_results.extend(hz_res)

    print(f"[2/5] Evaluating CPU load/store, JALR and misaligned-trap Mutants ({len(LSU_MUTANTS)} Mutants)...")
    all_results.extend(test_lsu_mutants(MUT_BUILD_DIR))

    print("[3/5] Evaluating ALU Mutants (5 Mutants)...")
    alu_res = test_alu_mutants(MUT_BUILD_DIR)
    all_results.extend(alu_res)

    print(f"[4/5] Evaluating AES-256 IP Mutants ({len(AES_MUTANTS)} Mutants, Gate 2 + Gate 3, CFG_MODE=1)...")
    aes_res = test_aes_mutants(MUT_BUILD_DIR)
    all_results.extend(aes_res)

    print("[5/5] Evaluating CPU-to-AXI Bridge Mutants (5 Mutants)...")
    brg_res = test_bridge_mutants(MUT_BUILD_DIR)
    all_results.extend(brg_res)

    # Summarize results
    total_mutants = len(all_results)
    killed_mutants = sum(1 for _, _, caught, _ in all_results if caught)
    survived_mutants = total_mutants - killed_mutants
    kill_rate = (killed_mutants / total_mutants) * 100.0 if total_mutants else 0.0

    print("\n" + "=" * 80)
    print("                   MUTATION RESULTS BREAKDOWN")
    print("=" * 80)
    print(f"{'Mutant ID':<10} | {'Module & Description':<42} | {'Status':<10} | {'Diagnostic Note':<25}")
    print("-" * 80)
    for mid, desc, caught, note in all_results:
        status_str = "[KILLED]" if caught else "[SURVIVED]"
        print(f"{mid:<10} | {desc:<42} | {status_str:<10} | {note:<25}")

    print("=" * 80)
    print(f"Total Mutants Injected : {total_mutants}")
    print(f"Mutants Killed         : {killed_mutants} ({kill_rate:.1f}%)")
    print(f"Mutants Survived       : {survived_mutants} ({100.0 - kill_rate:.1f}%)")
    print("=" * 80)

    survived_list = [f"{mid} ({desc})" for mid, desc, caught, _ in all_results if not caught]
    if survived_list:
        print("\nSurvived Mutants List (Requires explanation or hardening by T70):")
        for s in survived_list:
            print(f"  - {s}")
    else:
        print("\nAll mutants successfully caught! 100% Mutation Kill Rate achieved!")

    stale = [mid for mid, _, _, note in all_results if note.startswith(("Target string", "Baseline failed"))]
    if stale:
        print(f"\n[FAIL] Mutants that could not be applied or judged: {', '.join(stale)}")
        return 1
    if kill_rate < 90.0:
        print(f"\n[FAIL] Mutation Kill Rate {kill_rate:.1f}% is below the target (>= 90%).")
        return 1
    print(f"\n[PASS] Mutation Kill Rate {kill_rate:.1f}% meets the target (>= 90%).")
    return 0


def main():
    rc = run_mutation_campaign()
    sys.exit(rc)


if __name__ == "__main__":
    main()
