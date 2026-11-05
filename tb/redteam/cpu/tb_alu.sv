`timescale 1ns/1ps
module tb_alu;
  reg [3:0] op; reg [31:0] a,b; wire [31:0] r; wire z,c;
  alu u(.alu_op(op),.a(a),.b(b),.result(r),.zero(z),.carry(c));
  reg [2:0] f3; reg en; wire t; reg [31:0] ba,bb;
  branch_cmp bc(.a(ba),.b(bb),.funct3(f3),.branch_en(en),.branch_taken(t));
  integer i,j;
  initial begin
    for (i=0;i<2000;i=i+1) begin
      a=$urandom; b=$urandom; if (i%7==0) a=32'h80000000; if (i%11==0) b=32'hffffffff; if (i%13==0) b=a;
      for (j=0;j<10;j=j+1) begin op=j; #1; $display("A %0d %h %h %h", j, a, b, r); end
      ba=a; bb=b; en=1;
      for (j=0;j<8;j=j+1) begin f3=j; #1; $display("B %0d %h %h %b", j, a, b, t); end
    end
    $finish;
  end
endmodule
