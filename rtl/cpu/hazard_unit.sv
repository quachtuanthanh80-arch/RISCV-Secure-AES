`timescale 1ns/1ps
module hazard_unit (
    input  logic       clk = 1'b0,
    input  logic       rst_n = 1'b1,

    input  logic [4:0] rs1_addr_EX,
    input  logic [4:0] rs2_addr_EX,
    input  logic [4:0] rd_addr_MEM,
    input  logic       RegWrite_MEM,
    input  logic [4:0] rd_addr_WB,
    input  logic       RegWrite_WB,
    
    input  logic       MemRead_EX,
    input  logic [4:0] rd_addr_EX,
    input  logic       RegWrite_EX = 1'b0,
    input  logic [4:0] rs1_addr_ID,
    input  logic [4:0] rs2_addr_ID,
    input  logic       Branch_ID = 1'b0,
    input  logic       branch_taken_ID,
    input  logic       jump_ID,
    input  logic       is_jalr_ID = 1'b0,

    input  logic       mem_valid = 1'b0,
    input  logic       mem_ready = 1'b1,
    
    output logic [1:0] forwardA_EX,
    output logic [1:0] forwardB_EX,
    
    output logic       stall_IF,
    output logic       stall_ID,
    output logic       stall_EX,
    output logic       stall_MEM,
    output logic       flush_ID,
    output logic       flush_EX,
    output logic       branch_raw_hazard
);

    // Logic chuyển tiếp (Forwarding): 00=Reg, 01=WB, 10=MEM
    always_comb begin
        if (RegWrite_MEM && (rd_addr_MEM != 5'd0) && (rd_addr_MEM == rs1_addr_EX)) begin
            forwardA_EX = 2'b10;
        end else if (RegWrite_WB && (rd_addr_WB != 5'd0) && (rd_addr_WB == rs1_addr_EX)) begin
            forwardA_EX = 2'b01;
        end else begin
            forwardA_EX = 2'b00;
        end
        
        if (RegWrite_MEM && (rd_addr_MEM != 5'd0) && (rd_addr_MEM == rs2_addr_EX)) begin
            forwardB_EX = 2'b10;
        end else if (RegWrite_WB && (rd_addr_WB != 5'd0) && (rd_addr_WB == rs2_addr_EX)) begin
            forwardB_EX = 2'b01;
        end else begin
            forwardB_EX = 2'b00;
        end
    end

    // Phát hiện Load-Use Hazard khi lệnh ở EX là LOAD ghi vào thanh ghi mà ID đang đọc
    logic load_use_hazard;
    assign load_use_hazard = MemRead_EX && (rd_addr_EX != 5'd0) && ((rd_addr_EX == rs1_addr_ID) || (rd_addr_EX == rs2_addr_ID));

    // Phát hiện Branch/JALR RAW Hazard khi lệnh ở EX hoặc MEM ghi vào thanh ghi mà Branch hoặc JALR ở ID cần đọc
    logic branch_hazard_rs1;
    logic branch_hazard_rs2;
    logic jalr_hazard_rs1;

    assign branch_hazard_rs1 = (rs1_addr_ID != 5'd0) && (
        (RegWrite_EX  && (rd_addr_EX  != 5'd0) && (rd_addr_EX  == rs1_addr_ID)) ||
        (RegWrite_MEM && (rd_addr_MEM != 5'd0) && (rd_addr_MEM == rs1_addr_ID))
    );
    assign branch_hazard_rs2 = (rs2_addr_ID != 5'd0) && (
        (RegWrite_EX  && (rd_addr_EX  != 5'd0) && (rd_addr_EX  == rs2_addr_ID)) ||
        (RegWrite_MEM && (rd_addr_MEM != 5'd0) && (rd_addr_MEM == rs2_addr_ID))
    );
    assign jalr_hazard_rs1 = (rs1_addr_ID != 5'd0) && (
        (RegWrite_EX  && (rd_addr_EX  != 5'd0) && (rd_addr_EX  == rs1_addr_ID)) ||
        (RegWrite_MEM && (rd_addr_MEM != 5'd0) && (rd_addr_MEM == rs1_addr_ID))
    );

    assign branch_raw_hazard = (Branch_ID  && (branch_hazard_rs1 || branch_hazard_rs2)) ||
                               (is_jalr_ID && jalr_hazard_rs1);

    // Phát hiện Memory Wait-State Hazard
    logic mem_busy;
    assign mem_busy = mem_valid && !mem_ready;

    // Constant-Time Branch Equalizer: Guarantees uniform 2-cycle branch latency
    // Taken branch: 1 cycle decode + 1 cycle flush_ID = 2 cycles.
    // Not-taken branch: 1 cycle decode + 1 cycle dummy bubble (stall IF/ID, flush EX) = 2 cycles.
    logic branch_equalizer_stall;

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            branch_equalizer_stall <= 1'b0;
        end else begin
            if (Branch_ID && !branch_taken_ID && !branch_raw_hazard && !load_use_hazard && !mem_busy && !branch_equalizer_stall) begin
                branch_equalizer_stall <= 1'b1;
            end else begin
                branch_equalizer_stall <= 1'b0;
            end
        end
    end

    // Logic Tạm dừng (Stall) và Xóa đường ống (Flush)
    always_comb begin
        stall_IF  = 1'b0;
        stall_ID  = 1'b0;
        stall_EX  = 1'b0;
        stall_MEM = 1'b0;
        flush_ID  = 1'b0;
        flush_EX  = 1'b0;

        if (mem_busy) begin
            // Multi-cycle memory wait state: freeze IF, ID, EX, MEM
            stall_IF  = 1'b1;
            stall_ID  = 1'b1;
            stall_EX  = 1'b1;
            stall_MEM = 1'b1;
        end else if (load_use_hazard || branch_raw_hazard) begin
            // Data RAW hazard: stall IF and ID, insert bubble in EX
            stall_IF = 1'b1;
            stall_ID = 1'b1;
            flush_EX = 1'b1;
        end else if (Branch_ID && !branch_taken_ID && !branch_equalizer_stall) begin
            // Constant-time branch equalizer: insert 1-cycle dummy bubble on not-taken branch
            stall_IF = 1'b1;
            stall_ID = 1'b1;
            flush_EX = 1'b1;
        end else if (branch_taken_ID || jump_ID) begin
            // Control hazard: flush mispredicted instruction in ID
            flush_ID = 1'b1;
        end
    end

`ifndef SYNTHESIS
    hazard_unit_sva u_hazard_sva (
        .clk             (clk),
        .rst_n           (rst_n),
        .rs1_addr_EX     (rs1_addr_EX),
        .rs2_addr_EX     (rs2_addr_EX),
        .rd_addr_MEM     (rd_addr_MEM),
        .RegWrite_MEM    (RegWrite_MEM),
        .rd_addr_WB      (rd_addr_WB),
        .RegWrite_WB     (RegWrite_WB),
        .MemRead_EX      (MemRead_EX),
        .rd_addr_EX      (rd_addr_EX),
        .rs1_addr_ID     (rs1_addr_ID),
        .rs2_addr_ID     (rs2_addr_ID),
        .branch_taken_ID (branch_taken_ID),
        .jump_ID         (jump_ID),
        .forwardA_EX     (forwardA_EX),
        .forwardB_EX     (forwardB_EX),
        .stall_IF        (stall_IF),
        .stall_ID        (stall_ID),
        .flush_ID        (flush_ID),
        .flush_EX        (flush_EX)
    );
`endif

endmodule
