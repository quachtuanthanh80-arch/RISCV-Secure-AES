`timescale 1ns/1ps
module imem #(
    parameter int MEM_WORDS = 4096,
    parameter     HEX_FILE  = ""
)(
    input  logic        clk,
    input  logic [31:0] a,
    output logic [31:0] rd,
    input  logic [31:0] a_jump,
    output logic [31:0] rd_jump
);

    (* ram_style = "block" *) logic [31:0] RAM[MEM_WORDS-1:0];

    localparam int ADDR_BITS = $clog2(MEM_WORDS);

    initial begin
        for (int i = 0; i < MEM_WORDS; i++) begin
            RAM[i] = 32'h0000_0013; // NOP (ADDI x0, x0, 0)
        end

`ifdef IMEM_INIT_HEX
        $readmemh(`IMEM_INIT_HEX, RAM);
`else
        if (HEX_FILE != "") begin
            $readmemh(HEX_FILE, RAM);
        end
`endif
        rd = RAM[0];
        rd_jump = RAM[0];
    end

    always_ff @(posedge clk) begin
        rd <= RAM[a[ADDR_BITS+1:2]];
        rd_jump <= RAM[a_jump[ADDR_BITS+1:2]];
    end

    wire _unused = &{1'b0, a[31:ADDR_BITS+2], a[1:0], a_jump[31:ADDR_BITS+2], a_jump[1:0]};

endmodule
