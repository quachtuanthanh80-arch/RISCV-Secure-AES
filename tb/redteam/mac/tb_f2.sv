`timescale 1ns/1ps
module tb_f;
  reg clk=0, rst_n=0; always #5 clk=~clk;
  reg start=0; reg signed [7:0] a=0,b=0; reg signed [15:0] c=0;
  wire signed [15:0] out, em, emad, thr; wire fd, valid, rb, sc;
  secure_mac #(.IN_WIDTH(8),.OUT_WIDTH(16),.USE_ADAPTIVE_THRESHOLD(0)) dut(.clk(clk),.rst_n(rst_n),.test_mode(1'b0),.a(a),.b(b),.c(c),.start(start),
    .context_reset(1'b0),.alpha_sel(1'b1),.cfg_anomaly_threshold(16'sh7FFE),.out(out),.fault_detected(fd),.valid(valid),.rollback(rb),.shadow_acc_corrupted(sc),
    .ewma_mean_out(em),.ewma_mad_out(emad),.active_threshold_out(thr));
  integer det, sdc, msk, t, tgt, mode, n; reg signed [31:0] exp; reg [15:0] mask; integer p1,p2;
  reg sawfd;
  task inject(input integer tg, input [15:0] m);
    begin
      case (tg)
        0: dut.reg_a = dut.reg_a ^ m[7:0];
        1: dut.reg_b = dut.reg_b ^ m[7:0];
        2: dut.reg_c = dut.reg_c ^ m;
        3: dut.pipe_product = dut.pipe_product ^ m;
        4: dut.pipe_c = dut.pipe_c ^ m;
        5: dut.pipe_mac_result = dut.pipe_mac_result ^ m;
      endcase
    end
  endtask
  function [15:0] mk(input integer nb, input integer w, input integer adj);
    integer q; reg [15:0] mm; integer x;
    begin mm=0;
      if (adj) begin x=$urandom%(w-1); mm=(16'h3<<x); end
      else begin q=0; while (q<nb) begin x=$urandom%w; if (!mm[x]) begin mm[x]=1; q=q+1; end end end
      mk=mm;
    end
  endfunction
  integer width [0:5]; integer cyc_at [0:5]; string names [0:5];
  initial begin
    width[0]=8; width[1]=8; width[2]=16; width[3]=16; width[4]=16; width[5]=16;
    names[0]="reg_a"; names[1]="reg_b"; names[2]="reg_c"; names[3]="pipe_product"; names[4]="pipe_c"; names[5]="pipe_mac_result";
    repeat(3) @(negedge clk); rst_n=1; repeat(2) @(negedge clk);
    for (tgt=0; tgt<6; tgt=tgt+1) for (mode=0; mode<3; mode=mode+1) begin
      det=0; sdc=0; msk=0;
      for (t=0;t<400;t=t+1) begin
        a=$random; b=$random; c=$random%8000; exp=a*b+c;
        mask = (mode==0)? mk(1,width[tgt],0) : (mode==1)? mk(2,width[tgt],0) : mk(2,width[tgt],1);
        @(negedge clk); start=1; @(negedge clk); start=0;       // valid_d1 here
        if (tgt<=2) begin #1 inject(tgt,mask); end
        @(negedge clk);                                           // valid_d2
        if (tgt==3||tgt==4) begin #1 inject(tgt,mask); end
        @(negedge clk);                                           // valid_d3
        if (tgt==5) begin #1 inject(tgt,mask); end
        @(negedge clk);                                           // out visible
        if (fd) det=det+1; else if (out!==exp[15:0]) begin sdc=sdc+1; if (tgt==4 && mode==0) $display("   SDC pipe_c: a=%0d b=%0d c=%0d mask=%h exp=%0d out=%0d", a,b,c,mask,exp,out); end else msk=msk+1;
        repeat(5) @(negedge clk);
      end
      $display("%-16s %s : detected=%3d SDC=%3d masked=%3d (of 400)", names[tgt], (mode==0)?"1-bit      ":(mode==1)?"2-bit rand ":"2-bit adjac.", det, sdc, msk);
    end
    $finish;
  end
endmodule
