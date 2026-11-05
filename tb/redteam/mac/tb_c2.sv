`timescale 1ns/1ps
module tb_c;
  reg aclk=0, aresetn=0; always #5 aclk=~aclk;
  reg [31:0] awaddr=0, araddr=0, wdata=0; reg [3:0] wstrb=4'hF;
  reg awvalid=0, wvalid=0, bready=0, arvalid=0, rready=0;
  wire awready, wready, bvalid, arready, rvalid; wire [1:0] bresp, rresp; wire [31:0] rdata;
  wire irq, mv, mrb; wire signed [15:0] mdo;
  secure_mac_axi #(.IN_WIDTH(8),.OUT_WIDTH(16),.USE_ADAPTIVE_THRESHOLD(0)) dut(
    .aclk(aclk),.aresetn(aresetn),
    .s_axi_awaddr(awaddr),.s_axi_awprot(3'b000),.s_axi_awvalid(awvalid),.s_axi_awready(awready),
    .s_axi_wdata(wdata),.s_axi_wstrb(wstrb),.s_axi_wvalid(wvalid),.s_axi_wready(wready),
    .s_axi_bresp(bresp),.s_axi_bvalid(bvalid),.s_axi_bready(bready),
    .s_axi_araddr(araddr),.s_axi_arprot(3'b000),.s_axi_arvalid(arvalid),.s_axi_arready(arready),
    .s_axi_rdata(rdata),.s_axi_rresp(rresp),.s_axi_rvalid(rvalid),.s_axi_rready(rready),
    .irq(irq),.mac_valid_out(mv),.mac_rollback_out(mrb),.mac_data_out(mdo));
  // simple combined write, 1 cycle, bready=1
  task wr(input [31:0] ad, input [31:0] d);
    begin @(negedge aclk); awaddr=ad; wdata=d; awvalid=1; wvalid=1; bready=1; @(negedge aclk); awvalid=0; wvalid=0; end
  endtask
  task rd(input [31:0] ad, output [31:0] d);
    begin @(negedge aclk); araddr=ad; arvalid=1; rready=1; #1 d=rdata; @(negedge aclk); arvalid=0; rready=0; end
  endtask
  reg [31:0] v; integer i, k;
  initial begin
    repeat(3) @(negedge aclk); aresetn=1; repeat(2) @(negedge aclk);
    wr(32'h0,32'h3); wr(32'h4,32'h4); wr(32'h8,32'h5); wr(32'h0C,32'h5); repeat(10) @(negedge aclk);
    rd(32'h14,v); $display("after op1 STATUS=0x%0h out=%0d", v, $signed(dut.mac_core_out));
    wr(32'h0,32'h7); // change operand
    wr(32'h0C,32'h5); // start op2
    rd(32'h14,v); $display("immediately after start of op2: STATUS=0x%0h (done bit1 stale?)", v);
    rd(32'h10,v); $display("   OUT reg read now = %0d (still old result)", $signed(v[15:0]));
    repeat(8) @(negedge aclk); rd(32'h10,v); $display("   OUT reg after completion = %0d", $signed(v[15:0]));
    // threshold CONFIG ignored when ADAPT=1 is tested in tb_b; here write read-only reg
    wr(32'h10,32'h1234); $display("write to RO OUT reg: bresp=%b", bresp);
    $finish;
  end
endmodule
