`timescale 1ns/1ps
`include "uvm_macros.svh"
import uvm_pkg::*;
import tb_uvm_pkg::*;

module tb_top;
    logic aclk;
    logic aresetn;

    // Clock generation (100 MHz -> 10ns period)
    initial begin
        aclk = 1'b0;
        forever #5 aclk = ~aclk;
    end

    // Reset sequence (Active-low, synchronous deassert)
    initial begin
        aresetn = 1'b0;
        repeat (10) @(posedge aclk);
        aresetn = 1'b1;
    end

    // Interface instantiation
    axil_if vif(aclk, aresetn);

    // DUT Instantiation
    secure_mac_axi #(
        .IN_WIDTH(8),
        .OUT_WIDTH(16),
        .C_S_AXI_DATA_WIDTH(32),
        .C_S_AXI_ADDR_WIDTH(32),
        .USE_ADAPTIVE_THRESHOLD(0)
    ) u_dut (
        .aclk(aclk),
        .aresetn(aresetn),
        .s_axi_awaddr(vif.awaddr),
        .s_axi_awprot(vif.awprot),
        .s_axi_awvalid(vif.awvalid),
        .s_axi_awready(vif.awready),
        .s_axi_wdata(vif.wdata),
        .s_axi_wstrb(vif.wstrb),
        .s_axi_wvalid(vif.wvalid),
        .s_axi_wready(vif.wready),
        .s_axi_bresp(vif.bresp),
        .s_axi_bvalid(vif.bvalid),
        .s_axi_bready(vif.bready),
        .s_axi_araddr(vif.araddr),
        .s_axi_arprot(vif.arprot),
        .s_axi_arvalid(vif.arvalid),
        .s_axi_arready(vif.arready),
        .s_axi_rdata(vif.rdata),
        .s_axi_rresp(vif.rresp),
        .s_axi_rvalid(vif.rvalid),
        .s_axi_rready(vif.rready),
        .irq(vif.irq),
        .mac_valid_out(vif.mac_valid_out),
        .mac_rollback_out(vif.mac_rollback_out),
        .mac_data_out(vif.mac_data_out)
    );

    initial begin
        uvm_config_db#(virtual axil_if)::set(null, "*", "vif", vif);
        run_test("mac_axi_test");
    end

endmodule
