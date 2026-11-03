`timescale 1ns/1ps
module regfile (
    input  logic        clk,
    input  logic        rst_n,
    
    input  logic [4:0]  rs1_addr,
    input  logic        rs1_en = 1'b1,
    output logic [31:0] rs1_data,
    
    input  logic [4:0]  rs2_addr,
    input  logic        rs2_en = 1'b1,
    output logic [31:0] rs2_data,
    
    input  logic        reg_write,
    input  logic [4:0]  rd_addr,
    input  logic [31:0] rd_data,

    output logic        regfile_ecc_fault,
    output logic [3:0]  rs1_parity_err,
    output logic [3:0]  rs2_parity_err
);

    function automatic logic calc_odd_parity(input logic [7:0] b);
        return ~(^b);
    endfunction

    logic [31:0] registers [31:0];
    logic [3:0]  reg_parity [31:0];
    integer i;

    wire [3:0] rd_parity_calc = {
        calc_odd_parity(rd_data[31:24]),
        calc_odd_parity(rd_data[23:16]),
        calc_odd_parity(rd_data[15:8]),
        calc_odd_parity(rd_data[7:0])
    };

    // Thao tác ghi (đồng bộ)
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            for (i = 0; i < 32; i = i + 1) begin
                registers[i]  <= 32'd0;
                reg_parity[i] <= 4'b1111; // 8'h00 odd parity is 1 per byte
            end
        end else begin
            if (reg_write && (rd_addr != 5'd0)) begin
                registers[rd_addr]  <= rd_data;
                reg_parity[rd_addr] <= rd_parity_calc;
            end
        end
    end

    // Thao tác đọc (bất đồng bộ) có chuyển tiếp nội bộ
    always_comb begin
        if (rs1_addr == 5'd0) begin
            rs1_data = 32'd0;
        end else if (reg_write && (rs1_addr == rd_addr)) begin
            rs1_data = rd_data; // Chuyển tiếp (Forwarding)
        end else begin
            rs1_data = registers[rs1_addr];
        end
        
        if (rs2_addr == 5'd0) begin
            rs2_data = 32'd0;
        end else if (reg_write && (rs2_addr == rd_addr)) begin
            rs2_data = rd_data; // Chuyển tiếp (Forwarding)
        end else begin
            rs2_data = registers[rs2_addr];
        end
    end

    // Kiểm tra tính toàn vẹn Parity
    wire [31:0] check_rs1_data   = (reg_write && (rs1_addr == rd_addr)) ? rd_data : registers[rs1_addr];
    wire [3:0]  check_rs1_parity = (reg_write && (rs1_addr == rd_addr)) ? rd_parity_calc : reg_parity[rs1_addr];

    wire [3:0]  calc_rs1_parity = {
        calc_odd_parity(check_rs1_data[31:24]),
        calc_odd_parity(check_rs1_data[23:16]),
        calc_odd_parity(check_rs1_data[15:8]),
        calc_odd_parity(check_rs1_data[7:0])
    };

    wire [31:0] check_rs2_data   = (reg_write && (rs2_addr == rd_addr)) ? rd_data : registers[rs2_addr];
    wire [3:0]  check_rs2_parity = (reg_write && (rs2_addr == rd_addr)) ? rd_parity_calc : reg_parity[rs2_addr];

    wire [3:0]  calc_rs2_parity = {
        calc_odd_parity(check_rs2_data[31:24]),
        calc_odd_parity(check_rs2_data[23:16]),
        calc_odd_parity(check_rs2_data[15:8]),
        calc_odd_parity(check_rs2_data[7:0])
    };

    assign rs1_parity_err = (rs1_addr != 5'd0) ? (check_rs1_parity ^ calc_rs1_parity) : 4'b0000;
    assign rs2_parity_err = (rs2_addr != 5'd0) ? (check_rs2_parity ^ calc_rs2_parity) : 4'b0000;

    assign regfile_ecc_fault = (rs1_en && (|rs1_parity_err)) || (rs2_en && (|rs2_parity_err));

endmodule
