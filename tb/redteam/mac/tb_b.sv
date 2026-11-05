`timescale 1ns/1ps
module tb_b;
  parameter ADAPT = 0;
  reg clk=0, rst_n=0;
  always #5 clk=~clk;
  reg test_mode=0, start=0, context_reset=0, alpha_sel=1;
  reg signed [7:0] a=0,b=0; reg signed [15:0] c=0;
  reg signed [15:0] cfg=0;
  wire signed [15:0] out, em, emad, thr; wire fd, valid, rb, sc;
  secure_mac #(.IN_WIDTH(8),.OUT_WIDTH(16),.USE_ADAPTIVE_THRESHOLD(ADAPT)) dut(
    .clk(clk),.rst_n(rst_n),.test_mode(test_mode),.a(a),.b(b),.c(c),.start(start),
    .context_reset(context_reset),.alpha_sel(alpha_sel),.cfg_anomaly_threshold(cfg),
    .out(out),.fault_detected(fd),.valid(valid),.rollback(rb),.shadow_acc_corrupted(sc),
    .ewma_mean_out(em),.ewma_mad_out(emad),.active_threshold_out(thr));
  integer n=0;
  always @(negedge clk) if (rst_n && valid) begin $display("  op%0d: fd=%b rb=%b out=%0d | thr=%0d mean=%0d mad=%0d warm=%b", n, fd, rb, out, thr, em, emad, dut.ewma_warmup_done); n=n+1; end
  task op(input signed [7:0] ta, input signed [7:0] tb_, input signed [15:0] tc);
    begin @(negedge clk); a=ta;b=tb_;c=tc;start=1; @(negedge clk); start=0; repeat(5) @(negedge clk); end
  endtask
  integer i;
  initial begin
    repeat(3) @(negedge clk); rst_n=1; repeat(2) @(negedge clk);
    if (ADAPT==0) begin
      $display("R1 cfg=100, result 5000"); cfg=100; op(100,50,0);
      $display("R2 cfg=-100 (negative), result 5000"); cfg=-100; op(100,50,0);
      $display("R3 cfg=-100, result 32000"); op(100,100,22000);
      $display("R4 cfg=0x7FFE (AXI reset default), result 32000"); cfg=16'sh7FFE; op(100,100,22000);
      $display("R5 cfg=0 -> ANOMALY 30000, result 31000"); cfg=0; op(100,100,21000);
      $display("R6 cfg=-20 -> all nonzero flagged?"); cfg=-20; op(1,1,1);
    end else begin
      $display("P0 warmup 16 ops of 100"); for (i=0;i<16;i=i+1) op(10,10,0);
      $display("P1 anomalies of 20000 repeated"); for (i=0;i<10;i=i+1) op(100,100,10000);
      $display("P2 context_reset pulse then anomaly 20000 again (tracker back to warmup)");
      @(negedge clk); context_reset=1; @(negedge clk); context_reset=0; op(100,100,10000);
    end
    $finish;
  end
endmodule
