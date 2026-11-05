`timescale 1ns/1ps
module tb_d;
  reg clk=0, rst_n=0; always #5 clk=~clk;
  reg start=0; reg signed [7:0] a=0,b=0; reg signed [15:0] c=0; reg [15:0] cfgu=16'sh7FFE; reg ts=0;
  wire signed [15:0] out, em, emad, thr; wire fd, valid, rb, sc;
  secure_mac #(.IN_WIDTH(8),.OUT_WIDTH(16),.USE_ADAPTIVE_THRESHOLD(0)) dut(.clk(clk),.rst_n(rst_n),.test_mode(1'b0),.a(a),.b(b),.c(c),.start(start),
    .context_reset(1'b0),.alpha_sel(1'b1),.cfg_anomaly_threshold(cfgu),.out(out),.fault_detected(fd),.valid(valid),.rollback(rb),.shadow_acc_corrupted(sc),
    .ewma_mean_out(em),.ewma_mad_out(emad),.active_threshold_out(thr));
  // reference queue
  reg signed [31:0] expq [0:65535]; integer wp=0, rp=0, nfault=0, nbad=0, nok=0, ovf=0;
  integer i; reg signed [31:0] exp;
  always @(negedge clk) if (rst_n && valid) begin
     exp = expq[rp]; rp=rp+1;
     if (fd) nfault=nfault+1; else if (out!==exp[15:0]) nbad=nbad+1; else nok=nok+1;
  end
  initial begin
    repeat(3) @(negedge clk); rst_n=1; repeat(2) @(negedge clk);
    for (i=0;i<20000;i=i+1) begin
      a=$random; b=$random; c=$random % 16000; start=1;
      expq[wp]=a*b+c; if ((a*b+c)>32767 || (a*b+c)< -32768) ovf=ovf+1; wp=wp+1;
      @(negedge clk);
    end
    start=0; repeat(8) @(negedge clk);
    $display("ops=%0d ok=%0d faults_flagged=%0d silent_bad=%0d overflow_cases=%0d", wp, nok, nfault, nbad, ovf);
    $finish;
  end
endmodule
