`timescale 1ns/1ps
// File: formal/fv_cpu_to_axi_master.sv
// Formal verification wrapper for AMBA AXI4-Lite master bridge compliance.
module fv_cpu_to_axi_master (
    input logic        clk,
    input logic        rst_n,
    input logic [31:0] mem_addr,
    input logic        mem_write,
    input logic [31:0] mem_wdata,
    input logic [3:0]  mem_wstrb,
    input logic        mem_valid,
    input logic        m_axi_awready,
    input logic        m_axi_wready,
    input logic [1:0]  m_axi_bresp,
    input logic        m_axi_bvalid,
    input logic        m_axi_arready,
    input logic [31:0] m_axi_rdata,
    input logic [1:0]  m_axi_rresp,
    input logic        m_axi_rvalid
);

    logic        mem_ready;
    logic [31:0] mem_rdata;
    logic [31:0] m_axi_awaddr;
    logic [2:0]  m_axi_awprot;
    logic        m_axi_awvalid;
    logic [31:0] m_axi_wdata;
    logic [3:0]  m_axi_wstrb;
    logic        m_axi_wvalid;
    logic        m_axi_bready;
    logic [31:0] m_axi_araddr;
    logic [2:0]  m_axi_arprot;
    logic        m_axi_arvalid;
    logic        m_axi_rready;

    cpu_to_axi_master #(
        .C_M_AXI_ADDR_WIDTH (32),
        .C_M_AXI_DATA_WIDTH (32)
    ) dut (
        .clk           (clk),
        .rst_n         (rst_n),
        .mem_addr      (mem_addr),
        .mem_write     (mem_write),
        .mem_wdata     (mem_wdata),
        .mem_wstrb     (mem_wstrb),
        .mem_valid     (mem_valid),
        .mem_ready     (mem_ready),
        .mem_rdata     (mem_rdata),
        .m_axi_awaddr  (m_axi_awaddr),
        .m_axi_awprot  (m_axi_awprot),
        .m_axi_awvalid (m_axi_awvalid),
        .m_axi_awready (m_axi_awready),
        .m_axi_wdata   (m_axi_wdata),
        .m_axi_wstrb   (m_axi_wstrb),
        .m_axi_wvalid  (m_axi_wvalid),
        .m_axi_wready  (m_axi_wready),
        .m_axi_bresp   (m_axi_bresp),
        .m_axi_bvalid  (m_axi_bvalid),
        .m_axi_bready  (m_axi_bready),
        .m_axi_araddr  (m_axi_araddr),
        .m_axi_arprot  (m_axi_arprot),
        .m_axi_arvalid (m_axi_arvalid),
        .m_axi_arready (m_axi_arready),
        .m_axi_rdata   (m_axi_rdata),
        .m_axi_rresp   (m_axi_rresp),
        .m_axi_rvalid  (m_axi_rvalid),
        .m_axi_rready  (m_axi_rready)
    );

    reg f_past_valid = 1'b0;
    reg f_rst_seen   = 1'b0;
    reg f_saw_aw_b4_w = 1'b0;
    reg f_saw_w_b4_aw = 1'b0;

    always @(posedge clk) begin
        f_past_valid <= 1'b1;
        if (!rst_n) begin
            f_rst_seen    <= 1'b1;
            f_saw_aw_b4_w <= 1'b0;
            f_saw_w_b4_aw <= 1'b0;
        end else begin
            if ((m_axi_awvalid && m_axi_awready) && (m_axi_wvalid && !m_axi_wready))
                f_saw_aw_b4_w <= 1'b1;
            if ((m_axi_wvalid && m_axi_wready) && (m_axi_awvalid && !m_axi_awready))
                f_saw_w_b4_aw <= 1'b1;
        end
    end

    always @(*) begin
        if (!f_past_valid) assume(!rst_n);
        if (!rst_n) begin
            assume(!m_axi_bvalid);
            assume(!m_axi_rvalid);
        end
        // Constant bus protection attributes
        assert(m_axi_awprot == 3'b001);
        assert(m_axi_arprot == 3'b001);
    end

    always @(posedge clk) begin
        if (!rst_n) begin
            assert(!m_axi_awvalid);
            assert(!m_axi_wvalid);
            assert(!m_axi_arvalid);
            assert(!m_axi_bready);
            assert(!m_axi_rready);
            assert(!mem_ready);
        end else if (f_past_valid && $past(rst_n)) begin
            // CPU contract: hold request stable while stalled
            if ($past(mem_valid) && !$past(mem_ready)) begin
                assume(mem_valid);
                assume(mem_addr  == $past(mem_addr));
                assume(mem_write == $past(mem_write));
                if ($past(mem_write)) begin
                    assume(mem_wdata == $past(mem_wdata));
                    assume(mem_wstrb == $past(mem_wstrb));
                end
            end

            // AXI4-Lite slave contract: hold B/R stable while stalled
            if ($past(m_axi_bvalid) && !$past(m_axi_bready)) begin
                assume(m_axi_bvalid);
                assume(m_axi_bresp == $past(m_axi_bresp));
            end
            if ($past(m_axi_rvalid) && !$past(m_axi_rready)) begin
                assume(m_axi_rvalid);
                assume(m_axi_rdata == $past(m_axi_rdata));
                assume(m_axi_rresp == $past(m_axi_rresp));
            end

            // Each issued request carries the CPU address, data and byte enables unchanged
            if (m_axi_awvalid && !$past(m_axi_awvalid))
                assert(m_axi_awaddr == $past(mem_addr));
            if (m_axi_wvalid && !$past(m_axi_wvalid)) begin
                assert(m_axi_wdata == $past(mem_wdata));
                assert(m_axi_wstrb == $past(mem_wstrb));
            end
            if (m_axi_arvalid && !$past(m_axi_arvalid))
                assert(m_axi_araddr == $past(mem_addr));

            // Master AXI4-Lite channel stability properties
            if ($past(m_axi_awvalid) && !$past(m_axi_awready)) begin
                assert(m_axi_awvalid);
                assert(m_axi_awaddr == $past(m_axi_awaddr));
                assert(m_axi_awprot == $past(m_axi_awprot));
            end
            if ($past(m_axi_wvalid) && !$past(m_axi_wready)) begin
                assert(m_axi_wvalid);
                assert(m_axi_wdata == $past(m_axi_wdata));
                assert(m_axi_wstrb == $past(m_axi_wstrb));
            end
            if ($past(m_axi_arvalid) && !$past(m_axi_arready)) begin
                assert(m_axi_arvalid);
                assert(m_axi_araddr == $past(m_axi_araddr));
                assert(m_axi_arprot == $past(m_axi_arprot));
            end

            // mem_ready is strictly a 1-cycle pulse
            if ($past(mem_ready)) begin
                assert(!mem_ready);
            end
        end

        // Non-vacuous reachability covers
        if (f_past_valid && rst_n && f_rst_seen) begin
            cover(mem_ready && mem_write);
            cover(mem_ready && !mem_write);
            cover(mem_ready && mem_write && m_axi_wstrb == 4'b0100);
            cover(mem_ready && mem_write && m_axi_wstrb == 4'b1100);
            cover(m_axi_awvalid && !m_axi_awready);
            cover(m_axi_wvalid  && !m_axi_wready);
            cover(m_axi_arvalid && !m_axi_arready);
            cover(f_saw_aw_b4_w && mem_ready);
            cover(f_saw_w_b4_aw && mem_ready);
        end
    end

endmodule
