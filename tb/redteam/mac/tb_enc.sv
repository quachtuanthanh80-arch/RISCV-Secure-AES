`timescale 1ns/1ps
module tb_enc;
  reg [7:0] i8; wire [1:0] o8; reg [15:0] i16; wire [1:0] o16; reg [31:0] i32; wire [1:0] o32;
  mod3_encoder_8b e8(.in(i8),.out(o8)); mod3_encoder_16b e16(.in(i16),.out(o16)); mod3_encoder_32b e32(.in(i32),.out(o32));
  integer i, bad8=0, bad16=0, bad32=0; integer v; integer r;
  initial begin
    for (i=0;i<256;i=i+1) begin i8=i; #1; v=$signed(i8); r=((v%3)+3)%3; if (o8!==r) bad8=bad8+1; end
    for (i=0;i<65536;i=i+1) begin i16=i; #1; v=$signed(i16); r=((v%3)+3)%3; if (o16!==r) bad16=bad16+1; end
    for (i=0;i<200000;i=i+1) begin i32=$urandom; #1; v=$signed(i32); r=((v%3)+3)%3; if (o32!==r) bad32=bad32+1; end
    $display("bad8=%0d bad16=%0d bad32=%0d", bad8,bad16,bad32); $finish;
  end
endmodule
