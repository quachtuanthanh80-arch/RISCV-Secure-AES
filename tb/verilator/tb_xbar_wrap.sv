`timescale 1ns/1ps
// File: tb/verilator/tb_xbar_wrap.sv
// Simulation wrapper connecting axi_interconnect_1m2s to dmem_axi and aes256_axi with live SVA.
module tb_xbar_wrap #(
    parameter int CFG_MODE = 1
)(
    input  logic        aclk,
    input  logic        aresetn,

    input  logic [31:0] s_axi_awaddr,
    input  logic [2:0]  s_axi_awprot,
    input  logic        s_axi_awvalid,
    output logic        s_axi_awready,

    input  logic [31:0] s_axi_wdata,
    input  logic [3:0]  s_axi_wstrb,
    input  logic        s_axi_wvalid,
    output logic        s_axi_wready,

    output logic [1:0]  s_axi_bresp,
    output logic        s_axi_bvalid,
    input  logic        s_axi_bready,

    input  logic [31:0] s_axi_araddr,
    input  logic [2:0]  s_axi_arprot,
    input  logic        s_axi_arvalid,
    output logic        s_axi_arready,

    output logic [31:0] s_axi_rdata,
    output logic [1:0]  s_axi_rresp,
    output logic        s_axi_rvalid,
    input  logic        s_axi_rready,

    output logic        irq
);

    logic [31:0] s0_awaddr, s0_wdata, s0_araddr, s0_rdata;
    logic [2:0]  s0_awprot, s0_arprot;
    logic [3:0]  s0_wstrb;
    logic [1:0]  s0_bresp, s0_rresp;
    logic        s0_awvalid, s0_awready, s0_wvalid, s0_wready, s0_bvalid, s0_bready;
    logic        s0_arvalid, s0_arready, s0_rvalid, s0_rready;

    logic [31:0] s1_awaddr, s1_wdata, s1_araddr, s1_rdata;
    logic [2:0]  s1_awprot, s1_arprot;
    logic [3:0]  s1_wstrb;
    logic [1:0]  s1_bresp, s1_rresp;
    logic        s1_awvalid, s1_awready, s1_wvalid, s1_wready, s1_bvalid, s1_bready;
    logic        s1_arvalid, s1_arready, s1_rvalid, s1_rready;

    axi_interconnect_1m2s #(
        .C_AXI_ADDR_WIDTH (32),
        .C_AXI_DATA_WIDTH (32)
    ) u_xbar (
        .aclk           (aclk),
        .aresetn        (aresetn),
        .s_axi_awaddr   (s_axi_awaddr),
        .s_axi_awprot   (s_axi_awprot),
        .s_axi_awvalid  (s_axi_awvalid),
        .s_axi_awready  (s_axi_awready),
        .s_axi_wdata    (s_axi_wdata),
        .s_axi_wstrb    (s_axi_wstrb),
        .s_axi_wvalid   (s_axi_wvalid),
        .s_axi_wready   (s_axi_wready),
        .s_axi_bresp    (s_axi_bresp),
        .s_axi_bvalid   (s_axi_bvalid),
        .s_axi_bready   (s_axi_bready),
        .s_axi_araddr   (s_axi_araddr),
        .s_axi_arprot   (s_axi_arprot),
        .s_axi_arvalid  (s_axi_arvalid),
        .s_axi_arready  (s_axi_arready),
        .s_axi_rdata    (s_axi_rdata),
        .s_axi_rresp    (s_axi_rresp),
        .s_axi_rvalid   (s_axi_rvalid),
        .s_axi_rready   (s_axi_rready),
        .m0_axi_awaddr  (s0_awaddr),
        .m0_axi_awprot  (s0_awprot),
        .m0_axi_awvalid (s0_awvalid),
        .m0_axi_awready (s0_awready),
        .m0_axi_wdata   (s0_wdata),
        .m0_axi_wstrb   (s0_wstrb),
        .m0_axi_wvalid  (s0_wvalid),
        .m0_axi_wready  (s0_wready),
        .m0_axi_bresp   (s0_bresp),
        .m0_axi_bvalid  (s0_bvalid),
        .m0_axi_bready  (s0_bready),
        .m0_axi_araddr  (s0_araddr),
        .m0_axi_arprot  (s0_arprot),
        .m0_axi_arvalid (s0_arvalid),
        .m0_axi_arready (s0_arready),
        .m0_axi_rdata   (s0_rdata),
        .m0_axi_rresp   (s0_rresp),
        .m0_axi_rvalid  (s0_rvalid),
        .m0_axi_rready  (s0_rready),
        .m1_axi_awaddr  (s1_awaddr),
        .m1_axi_awprot  (s1_awprot),
        .m1_axi_awvalid (s1_awvalid),
        .m1_axi_awready (s1_awready),
        .m1_axi_wdata   (s1_wdata),
        .m1_axi_wstrb   (s1_wstrb),
        .m1_axi_wvalid  (s1_wvalid),
        .m1_axi_wready  (s1_wready),
        .m1_axi_bresp   (s1_bresp),
        .m1_axi_bvalid  (s1_bvalid),
        .m1_axi_bready  (s1_bready),
        .m1_axi_araddr  (s1_araddr),
        .m1_axi_arprot  (s1_arprot),
        .m1_axi_arvalid (s1_arvalid),
        .m1_axi_arready (s1_arready),
        .m1_axi_rdata   (s1_rdata),
        .m1_axi_rresp   (s1_rresp),
        .m1_axi_rvalid  (s1_rvalid),
        .m1_axi_rready  (s1_rready)
    );

    dmem_axi #(
        .C_S_AXI_DATA_WIDTH (32),
        .C_S_AXI_ADDR_WIDTH (32)
    ) u_dmem_axi (
        .aclk          (aclk),
        .aresetn       (aresetn),
        .s_axi_awaddr  (s0_awaddr),
        .s_axi_awprot  (s0_awprot),
        .s_axi_awvalid (s0_awvalid),
        .s_axi_awready (s0_awready),
        .s_axi_wdata   (s0_wdata),
        .s_axi_wstrb   (s0_wstrb),
        .s_axi_wvalid  (s0_wvalid),
        .s_axi_wready  (s0_wready),
        .s_axi_bresp   (s0_bresp),
        .s_axi_bvalid  (s0_bvalid),
        .s_axi_bready  (s0_bready),
        .s_axi_araddr  (s0_araddr),
        .s_axi_arprot  (s0_arprot),
        .s_axi_arvalid (s0_arvalid),
        .s_axi_arready (s0_arready),
        .s_axi_rdata   (s0_rdata),
        .s_axi_rresp   (s0_rresp),
        .s_axi_rvalid  (s0_rvalid),
        .s_axi_rready  (s0_rready)
    );

    aes256_axi #(
        .CFG_MODE           (CFG_MODE),
        .C_S_AXI_ADDR_WIDTH (32),
        .C_S_AXI_DATA_WIDTH (32)
    ) u_aes256_axi (
        .aclk          (aclk),
        .aresetn       (aresetn),
        .s_axi_awaddr  (s1_awaddr),
        .s_axi_awprot  (s1_awprot),
        .s_axi_awvalid (s1_awvalid),
        .s_axi_awready (s1_awready),
        .s_axi_wdata   (s1_wdata),
        .s_axi_wstrb   (s1_wstrb),
        .s_axi_wvalid  (s1_wvalid),
        .s_axi_wready  (s1_wready),
        .s_axi_bresp   (s1_bresp),
        .s_axi_bvalid  (s1_bvalid),
        .s_axi_bready  (s1_bready),
        .s_axi_araddr  (s1_araddr),
        .s_axi_arprot  (s1_arprot),
        .s_axi_arvalid (s1_arvalid),
        .s_axi_arready (s1_arready),
        .s_axi_rdata   (s1_rdata),
        .s_axi_rresp   (s1_rresp),
        .s_axi_rvalid  (s1_rvalid),
        .s_axi_rready  (s1_rready),
        .irq           (irq)
    );

endmodule
