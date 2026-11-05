`timescale 1ns/1ps

`ifndef SVA_FAIL
`define SVA_FAIL(msg) $fatal(1, "SVA-FAIL %s", msg)
`endif

module hazard_unit_sva (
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
    input logic [4:0] rs1_addr_ID,
    input logic [4:0] rs2_addr_ID,
    input logic       branch_taken_ID,
    input logic       jump_ID,
    
    input logic [1:0] forwardA_EX,
    input logic [1:0] forwardB_EX,
    input logic       stall_IF,
    input logic       stall_ID,
    input logic       flush_ID,
    input logic       flush_EX
);

    // Primary clocked checker (Layer 1)
    always @(posedge clk) begin
        if (rst_n !== 1'b0) begin
            // SVA 1: Load-Use Hazard Stall & Bubble Invariant
            if (MemRead_EX && (rd_addr_EX != 5'd0) && 
                ((rd_addr_EX == rs1_addr_ID) || (rd_addr_EX == rs2_addr_ID))) begin
                if (!(stall_IF == 1'b1 && stall_ID == 1'b1 && flush_EX == 1'b1)) begin
                    `SVA_FAIL("[SVA-HAZARD FAIL] Load-Use hazard did not trigger stall and flush_EX (stall_IF=1, stall_ID=1, flush_EX=1)!");
                end
            end

            // SVA 2: Branch/Jump Misprediction Flush Invariant
            if (!stall_ID && (branch_taken_ID || jump_ID)) begin
                if (flush_ID !== 1'b1) begin
                    `SVA_FAIL("[SVA-HAZARD FAIL] Branch/Jump did not trigger flush_ID!");
                end
            end

            // SVA 3: Forwarding Priority Precedence (EX/MEM over MEM/WB)
            if (RegWrite_MEM && RegWrite_WB && (rd_addr_MEM != 5'd0) && (rd_addr_MEM == rd_addr_WB)) begin
                if (rs1_addr_EX == rd_addr_MEM) begin
                    if (forwardA_EX !== 2'b10) begin
                        `SVA_FAIL("[SVA-HAZARD FAIL] Forwarding A did not prioritize EX/MEM over MEM/WB!");
                    end
                end
                if (rs2_addr_EX == rd_addr_MEM) begin
                    if (forwardB_EX !== 2'b10) begin
                        `SVA_FAIL("[SVA-HAZARD FAIL] Forwarding B did not prioritize EX/MEM over MEM/WB!");
                    end
                end
            end

            // SVA 4: Forwarding Validity & Symmetry for rs1 and rs2
            if (forwardA_EX == 2'b10) begin
                if (!RegWrite_MEM || rd_addr_MEM == 5'd0 || rd_addr_MEM != rs1_addr_EX) begin
                    `SVA_FAIL("[SVA-HAZARD FAIL] Invalid forwardA_EX=2'b10 (MEM) condition violated!");
                end
            end
            if (forwardB_EX == 2'b10) begin
                if (!RegWrite_MEM || rd_addr_MEM == 5'd0 || rd_addr_MEM != rs2_addr_EX) begin
                    `SVA_FAIL("[SVA-HAZARD FAIL] Invalid forwardB_EX=2'b10 (MEM) condition violated!");
                end
            end
            if (forwardA_EX == 2'b01) begin
                if (!RegWrite_WB || rd_addr_WB == 5'd0 || rd_addr_WB != rs1_addr_EX) begin
                    `SVA_FAIL("[SVA-HAZARD FAIL] Invalid forwardA_EX=2'b01 (WB) condition violated!");
                end
            end
            if (forwardB_EX == 2'b01) begin
                if (!RegWrite_WB || rd_addr_WB == 5'd0 || rd_addr_WB != rs2_addr_EX) begin
                    `SVA_FAIL("[SVA-HAZARD FAIL] Invalid forwardB_EX=2'b01 (WB) condition violated!");
                end
            end

            // SVA 5: Never forward to/from x0
            if (rd_addr_MEM == 5'd0) begin
                if (forwardA_EX == 2'b10 || forwardB_EX == 2'b10) begin
                    `SVA_FAIL("[SVA-HAZARD FAIL] Forwarding triggered from x0 in MEM stage!");
                end
            end
            if (rd_addr_WB == 5'd0) begin
                if (forwardA_EX == 2'b01 || forwardB_EX == 2'b01) begin
                    `SVA_FAIL("[SVA-HAZARD FAIL] Forwarding triggered from x0 in WB stage!");
                end
            end
        end
    end

    // Combinational evaluation for unit testbenches where clk does not toggle
    always @* begin
        #0;
        if (rst_n !== 1'b0) begin
            // SVA 1: Load-Use Hazard Stall & Bubble Invariant
            if (MemRead_EX && (rd_addr_EX != 5'd0) && 
                ((rd_addr_EX == rs1_addr_ID) || (rd_addr_EX == rs2_addr_ID))) begin
                if (!(stall_IF == 1'b1 && stall_ID == 1'b1 && flush_EX == 1'b1)) begin
                    `SVA_FAIL("[SVA-HAZARD FAIL] Load-Use hazard did not trigger stall and flush_EX (stall_IF=1, stall_ID=1, flush_EX=1)!");
                end
            end

            // SVA 2: Branch/Jump Misprediction Flush Invariant
            if (!stall_ID && (branch_taken_ID || jump_ID)) begin
                if (flush_ID !== 1'b1) begin
                    `SVA_FAIL("[SVA-HAZARD FAIL] Branch/Jump did not trigger flush_ID!");
                end
            end

            // SVA 3: Forwarding Priority Precedence (EX/MEM over MEM/WB)
            if (RegWrite_MEM && RegWrite_WB && (rd_addr_MEM != 5'd0) && (rd_addr_MEM == rd_addr_WB)) begin
                if (rs1_addr_EX == rd_addr_MEM) begin
                    if (forwardA_EX !== 2'b10) begin
                        `SVA_FAIL("[SVA-HAZARD FAIL] Forwarding A did not prioritize EX/MEM over MEM/WB!");
                    end
                end
                if (rs2_addr_EX == rd_addr_MEM) begin
                    if (forwardB_EX !== 2'b10) begin
                        `SVA_FAIL("[SVA-HAZARD FAIL] Forwarding B did not prioritize EX/MEM over MEM/WB!");
                    end
                end
            end

            // SVA 4: Forwarding Validity & Symmetry for rs1 and rs2
            if (forwardA_EX == 2'b10) begin
                if (!RegWrite_MEM || rd_addr_MEM == 5'd0 || rd_addr_MEM != rs1_addr_EX) begin
                    `SVA_FAIL("[SVA-HAZARD FAIL] Invalid forwardA_EX=2'b10 (MEM) condition violated!");
                end
            end
            if (forwardB_EX == 2'b10) begin
                if (!RegWrite_MEM || rd_addr_MEM == 5'd0 || rd_addr_MEM != rs2_addr_EX) begin
                    `SVA_FAIL("[SVA-HAZARD FAIL] Invalid forwardB_EX=2'b10 (MEM) condition violated!");
                end
            end
            if (forwardA_EX == 2'b01) begin
                if (!RegWrite_WB || rd_addr_WB == 5'd0 || rd_addr_WB != rs1_addr_EX) begin
                    `SVA_FAIL("[SVA-HAZARD FAIL] Invalid forwardA_EX=2'b01 (WB) condition violated!");
                end
            end
            if (forwardB_EX == 2'b01) begin
                if (!RegWrite_WB || rd_addr_WB == 5'd0 || rd_addr_WB != rs2_addr_EX) begin
                    `SVA_FAIL("[SVA-HAZARD FAIL] Invalid forwardB_EX=2'b01 (WB) condition violated!");
                end
            end

            // SVA 5: Never forward to/from x0
            if (rd_addr_MEM == 5'd0) begin
                if (forwardA_EX == 2'b10 || forwardB_EX == 2'b10) begin
                    `SVA_FAIL("[SVA-HAZARD FAIL] Forwarding triggered from x0 in MEM stage!");
                end
            end
            if (rd_addr_WB == 5'd0) begin
                if (forwardA_EX == 2'b01 || forwardB_EX == 2'b01) begin
                    `SVA_FAIL("[SVA-HAZARD FAIL] Forwarding triggered from x0 in WB stage!");
                end
            end
        end
    end

endmodule
