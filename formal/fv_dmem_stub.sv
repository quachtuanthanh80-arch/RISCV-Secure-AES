`timescale 1ns/1ps
// File: formal/fv_dmem_stub.sv
// Unconstrained formal abstraction of 4 KB dmem for dmem_axi AXI4-Lite proof.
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
    (* anyseq *) logic [31:0] f_rd;
    assign rd = f_rd;
endmodule
