`timescale 1ns/1ps
module tb;
  reg clk=0, rst_n=0; wire irq;
  top_module_axi dut(.clk(clk),.rst_n(rst_n),.irq(irq));
  always #5 clk=~clk;
  integer cyc=0;
  always @(posedge clk) begin
    cyc<=cyc+1;
    if (dut.cpu_mem_valid)
      $display("%0d %s addr=%h wdata=%h rdata=%h ready=%b bresp=%b rresp=%b", cyc, dut.cpu_mem_write?"WR":"RD", dut.cpu_mem_addr, dut.cpu_mem_wdata, dut.cpu_mem_rdata, dut.cpu_mem_ready, dut.m_axi_bresp, dut.m_axi_rresp);
  end
  initial begin #100 rst_n=1; #1500 $finish; end
endmodule
