`timescale 1ns/1ps
module imem (input logic [31:0] a, output logic [31:0] rd);
  logic [31:0] RAM[63:0];
  integer i;
  initial begin
    for (i=0;i<64;i=i+1) RAM[i]=32'h00000013;
    RAM[0]=32'h05500093;   // addi x1,x0,0x55
    RAM[1]=32'h200002B7;   // lui x5,0x20000 (unmapped region)
    RAM[2]=32'h0012A023;   // sw x1,0(x5)  -> DECERR
    RAM[3]=32'h0002A103;   // lw x2,0(x5)  -> DECERR
    RAM[4]=32'h10102023;   // sw x1,256(x0) alias of word0
    RAM[5]=32'h00002183;   // lw x3,0(x0)
    RAM[6]=32'h00102123;   // sw x1,2(x0)  misaligned
    RAM[7]=32'h00002203;   // lw x4,0(x0)
    RAM[8]=32'h0000006F;
  end
  assign rd = RAM[a[7:2]];
endmodule
