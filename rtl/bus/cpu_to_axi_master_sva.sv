`timescale 1ns/1ps

`ifndef SVA_FAIL
`define SVA_FAIL(msg) $fatal(1, "SVA-FAIL %s", msg)
`endif

module cpu_to_axi_master_sva #(
    parameter integer C_M_AXI_ADDR_WIDTH = 32,
    parameter integer C_M_AXI_DATA_WIDTH = 32
)(
    input logic                            clk,
    input logic                            rst_n,

    input logic [C_M_AXI_ADDR_WIDTH-1:0]   mem_addr,
    input logic                            mem_write,
    input logic [C_M_AXI_DATA_WIDTH-1:0]   mem_wdata,
    input logic [(C_M_AXI_DATA_WIDTH/8)-1:0] mem_wstrb,
    input logic                            mem_valid,
    input logic                            mem_ready,
    input logic [C_M_AXI_DATA_WIDTH-1:0]   mem_rdata,

    input logic [C_M_AXI_ADDR_WIDTH-1:0]   m_axi_awaddr,
    input logic [2:0]                      m_axi_awprot,
    input logic                            m_axi_awvalid,
    input logic                            m_axi_awready,
    input logic [C_M_AXI_DATA_WIDTH-1:0]   m_axi_wdata,
    input logic [(C_M_AXI_DATA_WIDTH/8)-1:0] m_axi_wstrb,
    input logic                            m_axi_wvalid,
    input logic                            m_axi_wready,
    input logic [1:0]                      m_axi_bresp,
    input logic                            m_axi_bvalid,
    input logic                            m_axi_bready,
    input logic [C_M_AXI_ADDR_WIDTH-1:0]   m_axi_araddr,
    input logic [2:0]                      m_axi_arprot,
    input logic                            m_axi_arvalid,
    input logic                            m_axi_arready,
    input logic [C_M_AXI_DATA_WIDTH-1:0]   m_axi_rdata,
    input logic [1:0]                      m_axi_rresp,
    input logic                            m_axi_rvalid,
    input logic                            m_axi_rready
);

    logic                            prev_rst_n;
    logic                            prev_mem_valid;
    logic                            prev_mem_ready;
    logic                            prev_mem_write;
    logic [C_M_AXI_ADDR_WIDTH-1:0]   prev_mem_addr;
    logic [C_M_AXI_DATA_WIDTH-1:0]   prev_mem_wdata;
    logic [(C_M_AXI_DATA_WIDTH/8)-1:0] prev_mem_wstrb;

    logic                            prev_awvalid;
    logic                            prev_awready;
    logic [C_M_AXI_ADDR_WIDTH-1:0]   prev_awaddr;
    logic [2:0]                      prev_awprot;
    logic                            prev_wvalid;
    logic                            prev_wready;
    logic [C_M_AXI_DATA_WIDTH-1:0]   prev_wdata;
    logic [(C_M_AXI_DATA_WIDTH/8)-1:0] prev_wstrb;
    logic                            prev_arvalid;
    logic                            prev_arready;
    logic [C_M_AXI_ADDR_WIDTH-1:0]   prev_araddr;
    logic [2:0]                      prev_arprot;

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            prev_rst_n     <= 1'b0;
            prev_mem_valid <= 1'b0;
            prev_mem_ready <= 1'b0;
            prev_mem_write <= 1'b0;
            prev_mem_addr  <= '0;
            prev_mem_wdata <= '0;
            prev_mem_wstrb <= '0;
            prev_awvalid   <= 1'b0;
            prev_awready   <= 1'b0;
            prev_awaddr    <= '0;
            prev_awprot    <= '0;
            prev_wvalid    <= 1'b0;
            prev_wready    <= 1'b0;
            prev_wdata     <= '0;
            prev_wstrb     <= '0;
            prev_arvalid   <= 1'b0;
            prev_arready   <= 1'b0;
            prev_araddr    <= '0;
            prev_arprot    <= '0;
        end else begin
            prev_rst_n     <= 1'b1;
            prev_mem_valid <= mem_valid;
            prev_mem_ready <= mem_ready;
            prev_mem_write <= mem_write;
            prev_mem_addr  <= mem_addr;
            prev_mem_wdata <= mem_wdata;
            prev_mem_wstrb <= mem_wstrb;
            prev_awvalid   <= m_axi_awvalid;
            prev_awready   <= m_axi_awready;
            prev_awaddr    <= m_axi_awaddr;
            prev_awprot    <= m_axi_awprot;
            prev_wvalid    <= m_axi_wvalid;
            prev_wready    <= m_axi_wready;
            prev_wdata     <= m_axi_wdata;
            prev_wstrb     <= m_axi_wstrb;
            prev_arvalid   <= m_axi_arvalid;
            prev_arready   <= m_axi_arready;
            prev_araddr    <= m_axi_araddr;
            prev_arprot    <= m_axi_arprot;
        end
    end

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            if (m_axi_awvalid || m_axi_wvalid || m_axi_arvalid || mem_ready) begin
                `SVA_FAIL("[SVA-BRIDGE FAIL] Valid/ready asserted during reset!");
            end
        end else if (prev_rst_n) begin
            // AXI4-Lite VALID & Payload stability while stalled
            if (prev_awvalid && !prev_awready) begin
                if (!m_axi_awvalid || m_axi_awaddr != prev_awaddr || m_axi_awprot != prev_awprot) begin
                    `SVA_FAIL("[SVA-BRIDGE FAIL] AW channel mutated or dropped before AWREADY!");
                end
            end
            if (prev_wvalid && !prev_wready) begin
                if (!m_axi_wvalid || m_axi_wdata != prev_wdata || m_axi_wstrb != prev_wstrb) begin
                    `SVA_FAIL("[SVA-BRIDGE FAIL] W channel mutated or dropped before WREADY!");
                end
            end
            if (prev_arvalid && !prev_arready) begin
                if (!m_axi_arvalid || m_axi_araddr != prev_araddr || m_axi_arprot != prev_arprot) begin
                    `SVA_FAIL("[SVA-BRIDGE FAIL] AR channel mutated or dropped before ARREADY!");
                end
            end

            // CPU request stability while stalled
            if (prev_mem_valid && !prev_mem_ready) begin
                if (!mem_valid || mem_addr != prev_mem_addr || mem_write != prev_mem_write) begin
                    `SVA_FAIL("[SVA-BRIDGE FAIL] CPU request mutated while stalled!");
                end
                if (mem_write && (mem_wdata != prev_mem_wdata || mem_wstrb != prev_mem_wstrb)) begin
                    `SVA_FAIL("[SVA-BRIDGE FAIL] CPU write data mutated while stalled!");
                end
            end

            // mem_ready is a 1-cycle registered pulse
            if (prev_mem_ready && mem_ready) begin
                `SVA_FAIL("[SVA-BRIDGE FAIL] mem_ready stayed high for >1 cycle!");
            end
        end
    end

    wire _unused_sva = &{1'b0, mem_rdata, m_axi_bresp, m_axi_bvalid, m_axi_bready,
                         m_axi_rdata, m_axi_rresp, m_axi_rvalid, m_axi_rready};

endmodule
