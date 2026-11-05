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
    $display("A1: AW first, W two cycles later (legal AXI), bready=1");
    @(negedge aclk); awaddr=32'h0; awvalid=1; bready=1; wvalid=0; wdata=32'h55;
    @(negedge aclk); awvalid=0;
    @(negedge aclk); wvalid=1; $display("   awready=%b wready=%b bvalid(during W)=%b", awready, wready, bvalid);
    @(negedge aclk); wvalid=0;
    repeat(3) @(negedge aclk);
    rd(32'h0, v); $display("   reg A after split write = 0x%0h (wanted 0x55)", v);
    $display("A2: addr aliasing: write A via 0xDEAD0000, awprot=000");
    wr(32'hDEAD0000, 32'h2A); $display("   bresp=%b", bresp); rd(32'h0, v); $display("   reg A = 0x%0h", v);
    $display("A3: CTRL write value 1 (start only) -> alpha_sel readback");
    rd(32'h0C, v); $display("   CTRL before = 0x%0h", v);
    wr(32'h0C, 32'h1); repeat(8) @(negedge aclk); rd(32'h0C, v); $display("   CTRL after start=1: 0x%0h (bit2 alpha_sel)", v);
    $display("A4: back-to-back writes with bready=0 -> bresp stability / lost B");
    @(negedge aclk); bready=0; awaddr=32'h00; wdata=1; awvalid=1; wvalid=1;
    @(negedge aclk); $display("   cyc1 bvalid=%b bresp=%b", bvalid, bresp);
    awaddr=32'h10; // read-only addr -> SLVERR for second write
    @(negedge aclk); $display("   cyc2 bvalid=%b bresp=%b (2nd write to RO addr accepted by slave: awready=%b)", bvalid, bresp, awready);
    awvalid=0; wvalid=0;
    @(negedge aclk); $display("   cyc3 bvalid=%b bresp=%b  <- bresp changed while bvalid stalled?", bvalid, bresp);
    @(negedge aclk); bready=1; @(negedge aclk); $display("   cyc5 bvalid=%b (only one B for two writes)", bvalid); bready=0;
    $display("A5: read data stability: AR with rready=0, then AR to other addr");
    @(negedge aclk); araddr=32'h00; arvalid=1; rready=0;
    @(negedge aclk); $display("   cyc1 rvalid=%b rdata=0x%0h", rvalid, rdata); araddr=32'h08;
    @(negedge aclk); $display("   cyc2 rvalid=%b rdata=0x%0h", rvalid, rdata); arvalid=0;
    @(negedge aclk); $display("   cyc3 rvalid=%b rdata=0x%0h  (rdata changed while rvalid stalled?)", rvalid, rdata);
    rready=1; @(negedge aclk); rready=0;
    $display("A6: test_mode via CTRL (bit3) -> permanent fault on every op");
    wr(32'h0, 32'h3); wr(32'h4, 32'h4); wr(32'h8, 32'h5);
    wr(32'h0C, 32'h1 | 32'h4); repeat(10) @(negedge aclk); rd(32'h14, v); $display("   STATUS (normal) = 0x%0h", v);
    wr(32'h0C, 32'h1 | 32'h4 | 32'h8); repeat(10) @(negedge aclk); rd(32'h14, v); $display("   STATUS (test_mode=1) = 0x%0h", v);
    wr(32'h0C, 32'h10); repeat(2) @(negedge aclk); rd(32'h14, v); $display("   STATUS after FLT_CLR = 0x%0h", v);
    wr(32'h0C, 32'h4); // clear test_mode
    $display("A7: fault sticky lost when START follows quickly / race with fault pulse");
    // make a fault: test_mode on, start, then wait fault pulse and measure sticky; then try clr at each offset
    for (k=0;k<8;k=k+1) begin
      wr(32'h0C, 32'h4); repeat(10) @(negedge aclk); wr(32'h0C, 32'h10); repeat(3) @(negedge aclk); // clean sticky
      wr(32'h0C, 32'h4|32'h8); wr(32'h0C, 32'h1|32'h4|32'h8);  // test_mode ON then start (start at cycle S)
      repeat(k) @(negedge aclk);
      wr(32'h14, 32'h1); // W1C at offset k
      repeat(12) @(negedge aclk); rd(32'h14, v);
      $display("   offset %0d: STATUS after = 0x%0h (fault bit0 = %b)", k, v, v[0]);
    end
    $finish;
  end
endmodule
