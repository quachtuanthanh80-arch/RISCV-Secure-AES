`timescale 1ns/1ps

module hazard_props (
    input logic       clk,
    input logic       rst_n,

    input logic [4:0] rs1_addr_EX,
    input logic [4:0] rs2_addr_EX,
    input logic [4:0] rd_addr_MEM,
    input logic       RegWrite_MEM,
    input logic [4:0] rd_addr_WB,
    input logic       RegWrite_WB,

    input logic       MemRead_EX,
    input logic [4:0] rd_addr_EX,
    input logic       RegWrite_EX,
    input logic [4:0] rs1_addr_ID,
    input logic [4:0] rs2_addr_ID,
    input logic       Branch_ID,
    input logic       branch_taken_ID,
    input logic       jump_ID,
    input logic       is_jalr_ID,

    input logic [1:0] forwardA_EX,
    input logic [1:0] forwardB_EX,

    input logic       stall_IF,
    input logic       stall_ID,
    input logic       stall_EX,
    input logic       stall_MEM,
    input logic       flush_ID,
    input logic       flush_EX,
    input logic       branch_raw_hazard
);

    // 1. Load-Use Hazard Stall Rule:
    // When instruction in EX is a LOAD and writes to rs1 or rs2 of ID,
    // pipeline must stall IF and ID, and insert a bubble (flush) into EX.
    property p_load_use_stall;
        @(posedge clk) disable iff (!rst_n)
        (MemRead_EX && (rd_addr_EX != 5'd0) && ((rd_addr_EX == rs1_addr_ID) || (rd_addr_EX == rs2_addr_ID)))
        |-> (stall_IF && stall_ID && flush_EX);
    endproperty
    assert_load_use_stall: assert property (p_load_use_stall)
        else $error("[SVA-FAIL] Hazard Unit: Load-Use Hazard did not stall IF/ID or flush EX!");

    // 2. Prohibition of Forwarding x0:
    // x0 is hardwired to zero in RISC-V; forwarding from x0 is strictly forbidden.
    property p_no_forward_x0_mem_A;
        @(posedge clk) disable iff (!rst_n)
        (rd_addr_MEM == 5'd0) |-> (forwardA_EX != 2'b10);
    endproperty
    assert_no_forward_x0_mem_A: assert property (p_no_forward_x0_mem_A)
        else $error("[SVA-FAIL] Hazard Unit: Illegal MEM forwarding from register x0 for operand A!");

    property p_no_forward_x0_wb_A;
        @(posedge clk) disable iff (!rst_n)
        (rd_addr_WB == 5'd0) |-> (forwardA_EX != 2'b01);
    endproperty
    assert_no_forward_x0_wb_A: assert property (p_no_forward_x0_wb_A)
        else $error("[SVA-FAIL] Hazard Unit: Illegal WB forwarding from register x0 for operand A!");

    property p_no_forward_x0_mem_B;
        @(posedge clk) disable iff (!rst_n)
        (rd_addr_MEM == 5'd0) |-> (forwardB_EX != 2'b10);
    endproperty
    assert_no_forward_x0_mem_B: assert property (p_no_forward_x0_mem_B)
        else $error("[SVA-FAIL] Hazard Unit: Illegal MEM forwarding from register x0 for operand B!");

    property p_no_forward_x0_wb_B;
        @(posedge clk) disable iff (!rst_n)
        (rd_addr_WB == 5'd0) |-> (forwardB_EX != 2'b01);
    endproperty
    assert_no_forward_x0_wb_B: assert property (p_no_forward_x0_wb_B)
        else $error("[SVA-FAIL] Hazard Unit: Illegal WB forwarding from register x0 for operand B!");

    // 3. Branch RAW Hazard Stall Rule:
    property p_branch_raw_stall;
        @(posedge clk) disable iff (!rst_n)
        branch_raw_hazard |-> (stall_IF && stall_ID && flush_EX);
    endproperty
    assert_branch_raw_stall: assert property (p_branch_raw_stall)
        else $error("[SVA-FAIL] Hazard Unit: Branch RAW hazard did not stall IF/ID or flush EX!");

    // -------------------------------------------------------------
    // Cover Properties for Hazard Unit Scenarios
    // -------------------------------------------------------------
    cov_load_use_hazard: cover property (
        @(posedge clk) disable iff (!rst_n)
        MemRead_EX && (rd_addr_EX != 5'd0) && ((rd_addr_EX == rs1_addr_ID) || (rd_addr_EX == rs2_addr_ID))
    );

    cov_forward_mem_A: cover property (
        @(posedge clk) disable iff (!rst_n) forwardA_EX == 2'b10
    );

    cov_forward_wb_A: cover property (
        @(posedge clk) disable iff (!rst_n) forwardA_EX == 2'b01
    );

    cov_forward_mem_B: cover property (
        @(posedge clk) disable iff (!rst_n) forwardB_EX == 2'b10
    );

    cov_forward_wb_B: cover property (
        @(posedge clk) disable iff (!rst_n) forwardB_EX == 2'b01
    );

    cov_branch_raw_hazard: cover property (
        @(posedge clk) disable iff (!rst_n) branch_raw_hazard
    );

    // Hit tracking for simulators (e.g. xsim) that ignore concurrent cover property statements
    bit hit_cov_load_use_hazard;
    bit hit_cov_forward_mem_A;
    bit hit_cov_forward_wb_A;
    bit hit_cov_forward_mem_B;
    bit hit_cov_forward_wb_B;
    bit hit_cov_branch_raw_hazard;

    always_ff @(posedge clk) begin
        if (rst_n) begin
            if (MemRead_EX && (rd_addr_EX != 5'd0) && ((rd_addr_EX == rs1_addr_ID) || (rd_addr_EX == rs2_addr_ID)))
                hit_cov_load_use_hazard <= 1'b1;
            if (forwardA_EX == 2'b10) hit_cov_forward_mem_A <= 1'b1;
            if (forwardA_EX == 2'b01) hit_cov_forward_wb_A <= 1'b1;
            if (forwardB_EX == 2'b10) hit_cov_forward_mem_B <= 1'b1;
            if (forwardB_EX == 2'b01) hit_cov_forward_wb_B <= 1'b1;
            if (branch_raw_hazard)    hit_cov_branch_raw_hazard <= 1'b1;
        end
    end

    final begin
        $display("[COVER_REPORT] hazard_props.cov_load_use_hazard = %s", hit_cov_load_use_hazard ? "HIT" : "UNHIT");
        $display("[COVER_REPORT] hazard_props.cov_forward_mem_A = %s", hit_cov_forward_mem_A ? "HIT" : "UNHIT");
        $display("[COVER_REPORT] hazard_props.cov_forward_wb_A = %s", hit_cov_forward_wb_A ? "HIT" : "UNHIT");
        $display("[COVER_REPORT] hazard_props.cov_forward_mem_B = %s", hit_cov_forward_mem_B ? "HIT" : "UNHIT");
        $display("[COVER_REPORT] hazard_props.cov_forward_wb_B = %s", hit_cov_forward_wb_B ? "HIT" : "UNHIT");
        $display("[COVER_REPORT] hazard_props.cov_branch_raw_hazard = %s", hit_cov_branch_raw_hazard ? "HIT" : "UNHIT");
    end

endmodule
