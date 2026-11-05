`timescale 1ns/1ps
module tb_a;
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
  integer cyc=0;
  always @(posedge clk) begin cyc<=cyc+1; end
  always @(negedge clk) if (rst_n && (valid||fd)) $display("  [cyc %0d] valid=%b fd=%b rb=%b out=%0d thr=%0d", cyc, valid, fd, rb, out, thr);
  task op(input signed [7:0] ta, input signed [7:0] tb_, input signed [15:0] tc);
    begin @(negedge clk); a=ta;b=tb_;c=tc;start=1; @(negedge clk); start=0; repeat(6) @(negedge clk); end
  endtask
  initial begin
    repeat(3) @(negedge clk); rst_n=1; repeat(2) @(negedge clk);
    $display("E1 normal 3*4+5"); op(3,4,5);
    $display("E2 overflow 100*100+30000 (legit true=40000, wraps)"); op(100,100,30000);
    $display("E2b overflow with ADAPT, small: 127*127+20000=36129"); op(127,127,20000);
    $display("E3 alias +3 on pipe_product (4*4+0=16 -> 19)");
    @(negedge clk); a=4;b=4;c=0;start=1; @(negedge clk); start=0; // valid_d1 now
    @(negedge clk); // valid_d2 now: pipe_product holds product
    #1 dut.pipe_product = dut.pipe_product ^ 16'h0003; $display("  injected: pipe_product=%0d", dut.pipe_product);
    repeat(6) @(negedge clk);
    $display("E3b single-bit flip pipe_product (control)");
    @(negedge clk); a=4;b=4;c=0;start=1; @(negedge clk); start=0;
    @(negedge clk);
    #1 dut.pipe_product = dut.pipe_product ^ 16'h0001;
    repeat(6) @(negedge clk);
    $display("E4 SEU reg_a bit0 at valid_d1 (4*4+0 -> 5*4)");
    @(negedge clk); a=4;b=4;c=0;start=1; @(negedge clk); start=0; #1 dut.reg_a = dut.reg_a ^ 8'h01;
    repeat(6) @(negedge clk);
    $display("E4b SEU reg_c bit 8 at valid_d1 (+256)");
    @(negedge clk); a=4;b=4;c=0;start=1; @(negedge clk); start=0; #1 dut.reg_c = dut.reg_c ^ 16'h0100;
    repeat(6) @(negedge clk);
    $display("E5 SEU pipe_mac_result bit 4 at valid_d3");
    @(negedge clk); a=4;b=4;c=0;start=1; @(negedge clk); start=0; @(negedge clk); @(negedge clk); // valid_d3 now
    #1 dut.pipe_mac_result = dut.pipe_mac_result ^ 16'h0010;
    repeat(6) @(negedge clk);
    $display("E6 phantom: flip valid_d1 in idle");
    @(negedge clk); #1 dut.valid_d1 = 1'b1;
    repeat(8) @(negedge clk);
    $display("E10 test_mode=1 then op 1*1+1");
    test_mode=1; op(1,1,1); test_mode=0;
    $finish;
  end
endmodule
