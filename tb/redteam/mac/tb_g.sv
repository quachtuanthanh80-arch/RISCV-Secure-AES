`timescale 1ns/1ps
module tb_g;
  reg clk=0, rst_n=0; always #5 clk=~clk;
  reg start=0; reg signed [7:0] a=0,b=0; reg signed [15:0] c=0; reg [15:0] cfgv=16'sh7FFE;
  wire signed [15:0] out, em, emad, thr; wire fd, valid, rb, sc;
  secure_mac #(.IN_WIDTH(8),.OUT_WIDTH(16),.USE_ADAPTIVE_THRESHOLD(0)) dut(.clk(clk),.rst_n(rst_n),.test_mode(1'b0),.a(a),.b(b),.c(c),.start(start),
    .context_reset(1'b0),.alpha_sel(1'b1),.cfg_anomaly_threshold(cfgv),.out(out),.fault_detected(fd),.valid(valid),.rollback(rb),.shadow_acc_corrupted(sc),
    .ewma_mean_out(em),.ewma_mad_out(emad),.active_threshold_out(thr));
  integer det=0, sdc=0, msk=0, t=0, bitk; reg signed [31:0] exp; integer sdc_even=0, sdc_odd=0;
  initial begin
    repeat(3) @(negedge clk); rst_n=1; repeat(2) @(negedge clk);
    while (t<6000) begin
      a=$random; b=$random; c=$random; exp=a*b+c;
      if (exp<=32767 && exp>=-32768) begin
        bitk=$urandom%16; t=t+1;
        @(negedge clk); start=1; @(negedge clk); start=0; @(negedge clk);
        #1 dut.pipe_c = dut.pipe_c ^ (16'h1<<bitk);
        @(negedge clk); @(negedge clk);
        if (fd) det=det+1; else if (out!==exp[15:0]) begin sdc=sdc+1; if (bitk%2==0) sdc_even=sdc_even+1; else sdc_odd=sdc_odd+1; end else msk=msk+1;
        repeat(4) @(negedge clk);
      end
    end
    $display("single-bit flips on pipe_c, full-range c: trials=%0d detected=%0d SDC=%0d (even-bit %0d, odd-bit %0d) masked=%0d", t, det, sdc, sdc_even, sdc_odd, msk);
    $finish;
  end
endmodule
