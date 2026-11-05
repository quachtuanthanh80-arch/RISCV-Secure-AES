#!/usr/bin/env python3
"""
Mutation Testing Framework for NCKH RISC-V + Secure MAC SoC Project.
Evaluates test suite fault-detection capabilities by injecting mutations into:
1. Hazard Unit (rtl/cpu/hazard_unit.sv)
2. ALU (rtl/cpu/alu.sv)
3. Secure MAC (rtl/mac/secure_mac.v)
4. Secure MAC AXI (rtl/mac/secure_mac_axi.v)
5. CPU to AXI Master Bridge (rtl/bus/cpu_to_axi_master.v)

Mutants include condition negation, operator replacement, and branch deletion.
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
module tb_bridge;
    logic clk, rst_n;
    logic [31:0] mem_addr, mem_wdata, mem_rdata;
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

    initial begin
        rst_n = 0; mem_valid = 0; mem_write = 0;
        m_axi_awready = 1; m_axi_wready = 1; m_axi_bvalid = 1; m_axi_bresp = 2'b00;
        m_axi_arready = 1; m_axi_rvalid = 1; m_axi_rresp = 2'b00; m_axi_rdata = 32'hCAFE;
        #20 rst_n = 1; #10;

        // Test 1: Write transaction
        mem_addr = 32'h1000; mem_wdata = 32'h1234; mem_write = 1; mem_valid = 1; #1;
        if (m_axi_awvalid !== 1'b1 || m_axi_wvalid !== 1'b1) begin
            $display("[FAIL] Bridge write valid mismatch!");
            $fatal(1);
        end
        if (mem_ready !== 1'b1) begin
            $display("[FAIL] Bridge mem_ready not asserted for write!");
            $fatal(1);
        end

        // Test 2: Read transaction
        mem_write = 0; mem_valid = 1; #1;
        if (m_axi_arvalid !== 1'b1) begin
            $display("[FAIL] Bridge read arvalid mismatch!");
            $fatal(1);
        end
        if (mem_ready !== 1'b1) begin
            $display("[FAIL] Bridge mem_ready not asserted for read!");
            $fatal(1);
        end

        $display("[PASS] All Bridge checks passed!");
        $finish(0);
    end
endmodule
"""

TB_MAC_SV = """`timescale 1ns/1ps
module tb_mac;
    logic clk, rst_n, start;
    logic signed [7:0]  a, b;
    logic signed [15:0] c;
    logic test_mode, context_reset, alpha_sel;
    logic signed [15:0] anomaly_threshold;
    logic signed [15:0] out;
    logic valid, fault_detected, rollback;
    logic shadow_acc_corrupted;
    logic [15:0] fault_event_count, rollback_event_count;

    secure_mac #(.IN_WIDTH(8), .OUT_WIDTH(16)) dut (.*);

    initial begin
        clk = 0;
        forever #5 clk = ~clk;
    end

    initial begin
        rst_n = 0; start = 0; a = 0; b = 0; c = 0;
        test_mode = 0; context_reset = 0; alpha_sel = 1;
        anomaly_threshold = 16'sd30000;
        #20 rst_n = 1; #20;

        // 1. Nominal operation: 10 * 5 + 100 = 150
        @(posedge clk);
        a = 8'sd10; b = 8'sd5; c = 16'sd100; start = 1'b1;
        @(posedge clk);
        start = 1'b0;

        repeat(5) @(posedge clk);
        if (out !== 16'sd150 || fault_detected !== 1'b0) begin
            $display("[FAIL] MAC nominal output mismatch: got %d, fault=%b", out, fault_detected);
            $fatal(1);
        end

        // 2. Test mode fault injection: test_mode triggers mod3_mismatch
        @(posedge clk);
        a = 8'sd20; b = 8'sd4; c = 16'sd0; start = 1'b1; test_mode = 1'b1;
        @(posedge clk);
        start = 1'b0;

        repeat(5) @(posedge clk);
        if (fault_detected !== 1'b1 || rollback !== 1'b1 || out !== 16'sd150) begin
            $display("[FAIL] MAC fault test failed: fault=%b, rollback=%b, out=%d (expected shadow 150)",
                     fault_detected, rollback, out);
            $fatal(1);
        end

        $display("[PASS] All MAC checks passed!");
        $finish(0);
    end
endmodule
"""

TB_MAC_AXI_SV = """`timescale 1ns/1ps
module tb_mac_axi;
    logic aclk, aresetn;
    logic [31:0] s_axi_awaddr, s_axi_wdata, s_axi_araddr, s_axi_rdata;
    logic [2:0]  s_axi_awprot, s_axi_arprot;
    logic [3:0]  s_axi_wstrb;
    logic s_axi_awvalid, s_axi_awready;
    logic s_axi_wvalid, s_axi_wready;
    logic [1:0]  s_axi_bresp, s_axi_rresp;
    logic s_axi_bvalid, s_axi_bready;
    logic s_axi_arvalid, s_axi_arready;
    logic s_axi_rvalid, s_axi_rready;
    logic interrupt_out;

    secure_mac_axi #(
        .IN_WIDTH(8), .OUT_WIDTH(16),
        .C_S_AXI_DATA_WIDTH(32), .C_S_AXI_ADDR_WIDTH(32)
    ) dut (.*);

    initial begin
        aclk = 0;
        forever #5 aclk = ~aclk;
    end

    task axi_write(input [31:0] addr, input [31:0] data);
        @(posedge aclk);
        s_axi_awaddr = addr; s_axi_awvalid = 1;
        s_axi_wdata = data;  s_axi_wstrb = 4'b1111; s_axi_wvalid = 1;
        s_axi_bready = 1;
        @(posedge aclk);
        while (!(s_axi_awready && s_axi_wready)) @(posedge aclk);
        s_axi_awvalid = 0; s_axi_wvalid = 0;
        while (!s_axi_bvalid) @(posedge aclk);
        s_axi_bready = 0;
    endtask

    task axi_read(input [31:0] addr, output [31:0] data);
        @(posedge aclk);
        s_axi_araddr = addr; s_axi_arvalid = 1; s_axi_rready = 1;
        @(posedge aclk);
        while (!s_axi_arready) @(posedge aclk);
        s_axi_arvalid = 0;
        while (!s_axi_rvalid) @(posedge aclk);
        data = s_axi_rdata;
        s_axi_rready = 0;
    endtask

    initial begin
        bit [31:0] rdata;
        aresetn = 0;
        s_axi_awvalid = 0; s_axi_wvalid = 0; s_axi_bready = 0;
        s_axi_arvalid = 0; s_axi_rready = 0;
        #20 aresetn = 1; #20;

        // Write A=10, B=5, C=100
        axi_write(32'h00, 32'd10);
        axi_write(32'h04, 32'd5);
        axi_write(32'h08, 32'd100);
        // Start
        axi_write(32'h0C, 32'd1);

        // Poll status
        repeat(10) @(posedge aclk);
        axi_read(32'h14, rdata);
        if (!rdata[1]) begin
            $display("[FAIL] AXI STATUS done bit not set!");
            $fatal(1);
        end

        // Read OUT
        axi_read(32'h10, rdata);
        if (rdata[15:0] !== 16'd150) begin
            $display("[FAIL] AXI OUT mismatch: expected 150, got %d", rdata);
            $fatal(1);
        end

        $display("[PASS] All AXI checks passed!");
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
            "end else if (branch_taken_ID || jump_ID) begin",
            "end else if (branch_taken_ID) begin",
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

    for mid, (desc, tgt, rep) in muts.items():
        if tgt not in src:
            results.append((mid, f"hazard_unit: {desc}", False, "Target string not matched"))
            continue

        mut_sv = mut_dir / "hazard_unit.sv"
        mut_sv.write_text(src.replace(tgt, rep), encoding="utf-8")

        # Compile mutated CPU
        vvp_file = mut_dir / "mut_cpu.vvp"
        cmd_compile = ["iverilog", "-g2012", "-o", str(vvp_file), str(mut_sv)] + files
        r_comp = subprocess.run(cmd_compile, cwd=mut_dir, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r_comp.returncode != 0:
            results.append((mid, f"hazard_unit: {desc}", True, "Compile error"))
            continue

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

        results.append((mid, f"hazard_unit: {desc}", caught, reason))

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


def test_mac_mutants(mut_dir: Path) -> List[Tuple[str, str, bool, str]]:
    results = []
    src_path = REPO_ROOT / "rtl" / "mac" / "secure_mac.v"
    src = src_path.read_text(encoding="utf-8").replace("\r\n", "\n")

    tb_path = mut_dir / "tb_mac.sv"
    tb_path.write_text(TB_MAC_SV, encoding="utf-8")

    dep_files = [
        REPO_ROOT / "rtl" / "mac" / "ewma_tracker.sv",
        REPO_ROOT / "rtl" / "mac" / "secure_mac_sva.sv",
        REPO_ROOT / "rtl" / "mac" / "ewma_tracker_sva.sv",
    ]

    muts = {
        "MAC_M1": (
            "Disable stage2 prod mismatch",
            "wire stage2_prod_mismatch = (stage2_prod_mod3 != expected_prod_mod3_comb);",
            "wire stage2_prod_mismatch = 1'b0;",
        ),
        "MAC_M2": (
            "Disable mod3 mismatch detection",
            "wire mod3_mismatch = (pipe_expected_mod3 != pipe_out_mod3) | test_mode_active;",
            "wire mod3_mismatch = 1'b0;",
        ),
        "MAC_M3": (
            "Suppress rollback on fault",
            "rollback                <= 1'b1;",
            "rollback                <= 1'b0;",
        ),
        "MAC_M4": (
            "Corrupt shadow accumulator checkpoint",
            "shadow_accumulator      <= pipe_mac_result;",
            "shadow_accumulator      <= '0;",
        ),
    }

    for mid, (desc, tgt, rep) in muts.items():
        if tgt not in src:
            results.append((mid, f"secure_mac: {desc}", False, "Target string not matched"))
            continue

        mut_mac = mut_dir / "secure_mac.v"
        mut_mac.write_text(src.replace(tgt, rep), encoding="utf-8")

        passed = run_iverilog_test([mut_mac] + dep_files + [tb_path], "tb_mac", mut_dir)
        caught = not passed
        results.append((mid, f"secure_mac: {desc}", caught, "Caught by MAC SVA / Golden check" if caught else "Survived"))

    return results


def test_mac_axi_mutants(mut_dir: Path) -> List[Tuple[str, str, bool, str]]:
    results = []
    src_path = REPO_ROOT / "rtl" / "mac" / "secure_mac_axi.v"
    src = src_path.read_text(encoding="utf-8").replace("\r\n", "\n")

    tb_path = mut_dir / "tb_mac_axi.sv"
    tb_path.write_text(TB_MAC_AXI_SV, encoding="utf-8")

    dep_files = [
        REPO_ROOT / "rtl" / "mac" / "secure_mac.v",
        REPO_ROOT / "rtl" / "mac" / "ewma_tracker.sv",
        REPO_ROOT / "rtl" / "mac" / "secure_mac_sva.sv",
        REPO_ROOT / "rtl" / "mac" / "ewma_tracker_sva.sv",
        REPO_ROOT / "rtl" / "mac" / "secure_mac_axi_sva.sv",
    ]

    muts = {
        "AXI_M1": (
            "Disable write handshake",
            "wire slv_reg_wren = s_axi_awvalid && s_axi_wvalid && s_axi_awready && s_axi_wready;",
            "wire slv_reg_wren = 1'b0;",
        ),
        "AXI_M2": (
            "Suppress done bit in status word",
            "(status_done_sticky     | mac_core_valid),",
            "1'b0,",
        ),
        "AXI_M3": (
            "Zero read output register",
            "ADDR_MAC_OUT:       reg_data_out = {{(C_S_AXI_DATA_WIDTH-OUT_WIDTH){mac_core_out[OUT_WIDTH-1]}}, mac_core_out};",
            "ADDR_MAC_OUT:       reg_data_out = 32'h0;",
        ),
    }

    for mid, (desc, tgt, rep) in muts.items():
        if tgt not in src:
            results.append((mid, f"secure_mac_axi: {desc}", False, "Target string not matched"))
            continue

        mut_axi = mut_dir / "secure_mac_axi.v"
        mut_axi.write_text(src.replace(tgt, rep), encoding="utf-8")

        passed = run_iverilog_test([mut_axi] + dep_files + [tb_path], "tb_mac_axi", mut_dir)
        caught = not passed
        results.append((mid, f"secure_mac_axi: {desc}", caught, "Caught by AXI Handshake/Data check" if caught else "Survived"))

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
            "assign m_axi_awvalid = is_write;",
            "assign m_axi_awvalid = 1'b0;",
        ),
        "BRG_M2": (
            "Drop ARVALID generation",
            "assign m_axi_arvalid = is_read;",
            "assign m_axi_arvalid = 1'b0;",
        ),
        "BRG_M3": (
            "Never assert mem_ready",
            "assign mem_ready = is_write ? (m_axi_bvalid & m_axi_awready & m_axi_wready) :\n                       is_read  ? (m_axi_rvalid & m_axi_arready) : 1'b1;",
            "assign mem_ready = 1'b0;",
        ),
    }

    for mid, (desc, tgt, rep) in muts.items():
        if tgt not in src:
            results.append((mid, f"bridge: {desc}", False, "Target string not matched"))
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
    print("Evaluating test suite kill rate across 5 core RTL hardware modules...\n")

    all_results = []

    print("[1/5] Evaluating Hazard Unit Mutants (7 Mutants)...")
    hz_res = test_hazard_unit_mutants(MUT_BUILD_DIR)
    all_results.extend(hz_res)

    print("[2/5] Evaluating ALU Mutants (5 Mutants)...")
    alu_res = test_alu_mutants(MUT_BUILD_DIR)
    all_results.extend(alu_res)

    print("[3/5] Evaluating Secure MAC Mutants (4 Mutants)...")
    mac_res = test_mac_mutants(MUT_BUILD_DIR)
    all_results.extend(mac_res)

    print("[4/5] Evaluating Secure MAC AXI Mutants (3 Mutants)...")
    axi_res = test_mac_axi_mutants(MUT_BUILD_DIR)
    all_results.extend(axi_res)

    print("[5/5] Evaluating CPU-to-AXI Bridge Mutants (3 Mutants)...")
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

    if kill_rate < 90.0:
        print(f"\n[NOTE] Baseline Mutation Kill Rate {kill_rate:.1f}% is below T70 gate target (>= 90%).")
    else:
        print(f"\n[PASS] Mutation Kill Rate {kill_rate:.1f}% meets T70 target (>= 90%)!")

    return 0


def main():
    rc = run_mutation_campaign()
    sys.exit(rc)


if __name__ == "__main__":
    main()
