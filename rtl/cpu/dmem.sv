`timescale 1ns/1ps
module dmem #(
    parameter int MEM_WORDS = 1024
)(
    input  logic        clk,
    input  logic        we,
    input  logic [3:0]  wstrb,
    input  logic [31:0] waddr,
    input  logic [31:0] raddr,
    input  logic [31:0] wd,
    output logic [31:0] rd
);

    localparam int ADDR_BITS = $clog2(MEM_WORDS);

    logic [31:0] RAM[MEM_WORDS-1:0];

    initial begin
        for (int i = 0; i < MEM_WORDS; i++) begin
            RAM[i] = 32'd0;
        end
    end

    always_ff @(posedge clk) begin
        if (we) begin
            if (wstrb[0]) RAM[waddr[ADDR_BITS+1:2]][7:0]   <= wd[7:0];
            if (wstrb[1]) RAM[waddr[ADDR_BITS+1:2]][15:8]  <= wd[15:8];
            if (wstrb[2]) RAM[waddr[ADDR_BITS+1:2]][23:16] <= wd[23:16];
            if (wstrb[3]) RAM[waddr[ADDR_BITS+1:2]][31:24] <= wd[31:24];
        end
    end

    assign rd = RAM[raddr[ADDR_BITS+1:2]];

    wire _unused = &{1'b0, waddr[31:ADDR_BITS+2], waddr[1:0], raddr[31:ADDR_BITS+2], raddr[1:0]};

endmodule
