`timescale 1ns/1ps

`ifndef SVA_FAIL
`define SVA_FAIL(msg) $fatal(1, "SVA-FAIL %s", msg)
`endif

module axi_interconnect_sva #(
    parameter integer C_AXI_ADDR_WIDTH = 32,
    parameter integer C_AXI_DATA_WIDTH = 32
)(
    input logic                            aclk,
    input logic                            aresetn,

    input logic [C_AXI_ADDR_WIDTH-1:0]     s_axi_awaddr,
    input logic [2:0]                      s_axi_awprot,
    input logic                            s_axi_awvalid,
    input logic                            s_axi_awready,
    input logic [C_AXI_DATA_WIDTH-1:0]     s_axi_wdata,
    input logic [(C_AXI_DATA_WIDTH/8)-1:0] s_axi_wstrb,
    input logic                            s_axi_wvalid,
    input logic                            s_axi_wready,
    input logic [1:0]                      s_axi_bresp,
    input logic                            s_axi_bvalid,
    input logic                            s_axi_bready,
    input logic [C_AXI_ADDR_WIDTH-1:0]     s_axi_araddr,
    input logic [2:0]                      s_axi_arprot,
    input logic                            s_axi_arvalid,
    input logic                            s_axi_arready,
    input logic [C_AXI_DATA_WIDTH-1:0]     s_axi_rdata,
    input logic [1:0]                      s_axi_rresp,
    input logic                            s_axi_rvalid,
    input logic                            s_axi_rready,

    input logic                            m0_axi_awvalid,
    input logic                            m0_axi_wvalid,
    input logic                            m0_axi_arvalid,

    input logic                            m1_axi_awvalid,
    input logic                            m1_axi_wvalid,
    input logic                            m1_axi_arvalid
);

    logic                            prev_aresetn;
    logic                            prev_awvalid;
    logic                            prev_awready;
    logic [C_AXI_ADDR_WIDTH-1:0]     prev_awaddr;
    logic                            prev_wvalid;
    logic                            prev_wready;
    logic [C_AXI_DATA_WIDTH-1:0]     prev_wdata;
    logic                            prev_arvalid;
    logic                            prev_arready;
    logic [C_AXI_ADDR_WIDTH-1:0]     prev_araddr;
    logic                            prev_bvalid;
    logic                            prev_bready;
    logic [1:0]                      prev_bresp;
    logic                            prev_rvalid;
    logic                            prev_rready;
    logic [C_AXI_DATA_WIDTH-1:0]     prev_rdata;
    logic [1:0]                      prev_rresp;

    always_ff @(posedge aclk or negedge aresetn) begin
        if (!aresetn) begin
            prev_aresetn <= 1'b0;
            prev_awvalid <= 1'b0;
            prev_awready <= 1'b0;
            prev_awaddr  <= '0;
            prev_wvalid  <= 1'b0;
            prev_wready  <= 1'b0;
            prev_wdata   <= '0;
            prev_arvalid <= 1'b0;
            prev_arready <= 1'b0;
            prev_araddr  <= '0;
            prev_bvalid  <= 1'b0;
            prev_bready  <= 1'b0;
            prev_bresp   <= '0;
            prev_rvalid  <= 1'b0;
            prev_rready  <= 1'b0;
            prev_rdata   <= '0;
            prev_rresp   <= '0;
        end else begin
            prev_aresetn <= 1'b1;
            prev_awvalid <= s_axi_awvalid;
            prev_awready <= s_axi_awready;
            prev_awaddr  <= s_axi_awaddr;
            prev_wvalid  <= s_axi_wvalid;
            prev_wready  <= s_axi_wready;
            prev_wdata   <= s_axi_wdata;
            prev_arvalid <= s_axi_arvalid;
            prev_arready <= s_axi_arready;
            prev_araddr  <= s_axi_araddr;
            prev_bvalid  <= s_axi_bvalid;
            prev_bready  <= s_axi_bready;
            prev_bresp   <= s_axi_bresp;
            prev_rvalid  <= s_axi_rvalid;
            prev_rready  <= s_axi_rready;
            prev_rdata   <= s_axi_rdata;
            prev_rresp   <= s_axi_rresp;
        end
    end

    always @(posedge aclk or negedge aresetn) begin
        if (!aresetn) begin
            if (s_axi_bvalid || s_axi_rvalid) begin
                `SVA_FAIL("[SVA-XBAR FAIL] s_axi_bvalid/rvalid high during reset!");
            end
        end else begin
            // Mutual exclusion on downstream routing
            if (m0_axi_awvalid && m1_axi_awvalid) `SVA_FAIL("[SVA-XBAR FAIL] Simultaneous m0/m1 AWVALID!");
            if (m0_axi_wvalid  && m1_axi_wvalid)  `SVA_FAIL("[SVA-XBAR FAIL] Simultaneous m0/m1 WVALID!");
            if (m0_axi_arvalid && m1_axi_arvalid) `SVA_FAIL("[SVA-XBAR FAIL] Simultaneous m0/m1 ARVALID!");

            if (prev_aresetn) begin
                if (prev_awvalid && !prev_awready && (!s_axi_awvalid || s_axi_awaddr != prev_awaddr)) begin
                    `SVA_FAIL("[SVA-XBAR FAIL] AW channel mutated while stalled!");
                end
                if (prev_wvalid && !prev_wready && (!s_axi_wvalid || s_axi_wdata != prev_wdata)) begin
                    `SVA_FAIL("[SVA-XBAR FAIL] W channel mutated while stalled!");
                end
                if (prev_arvalid && !prev_arready && (!s_axi_arvalid || s_axi_araddr != prev_araddr)) begin
                    `SVA_FAIL("[SVA-XBAR FAIL] AR channel mutated while stalled!");
                end
                if (prev_bvalid && !prev_bready && (!s_axi_bvalid || s_axi_bresp != prev_bresp)) begin
                    `SVA_FAIL("[SVA-XBAR FAIL] B response mutated before BREADY!");
                end
                if (prev_rvalid && !prev_rready && (!s_axi_rvalid || s_axi_rdata != prev_rdata || s_axi_rresp != prev_rresp)) begin
                    `SVA_FAIL("[SVA-XBAR FAIL] R response mutated before RREADY!");
                end
            end
        end
    end

    wire _unused_sva = &{1'b0, s_axi_awprot, s_axi_wstrb, s_axi_arprot};

endmodule
