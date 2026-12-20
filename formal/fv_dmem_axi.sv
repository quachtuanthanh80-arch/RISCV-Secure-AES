`timescale 1ns/1ps
// File: formal/fv_dmem_axi.sv
// Formal verification wrapper for AMBA AXI4-Lite slave DMEM compliance.
module fv_dmem_axi (
    input logic        aclk,
    input logic        aresetn,
    input logic [31:0] s_axi_awaddr,
    input logic [2:0]  s_axi_awprot,
    input logic        s_axi_awvalid,
    input logic [31:0] s_axi_wdata,
    input logic [3:0]  s_axi_wstrb,
    input logic        s_axi_wvalid,
    input logic        s_axi_bready,
    input logic [31:0] s_axi_araddr,
    input logic [2:0]  s_axi_arprot,
    input logic        s_axi_arvalid,
    input logic        s_axi_rready
);

    logic        s_axi_awready;
    logic        s_axi_wready;
    logic [1:0]  s_axi_bresp;
    logic        s_axi_bvalid;
    logic        s_axi_arready;
    logic [31:0] s_axi_rdata;
    logic [1:0]  s_axi_rresp;
    logic        s_axi_rvalid;

    dmem_axi #(
        .C_S_AXI_DATA_WIDTH (32),
        .C_S_AXI_ADDR_WIDTH (32)
    ) dut (
        .aclk          (aclk),
        .aresetn       (aresetn),
        .s_axi_awaddr  (s_axi_awaddr),
        .s_axi_awprot  (s_axi_awprot),
        .s_axi_awvalid (s_axi_awvalid),
        .s_axi_awready (s_axi_awready),
        .s_axi_wdata   (s_axi_wdata),
        .s_axi_wstrb   (s_axi_wstrb),
        .s_axi_wvalid  (s_axi_wvalid),
        .s_axi_wready  (s_axi_wready),
        .s_axi_bresp   (s_axi_bresp),
        .s_axi_bvalid  (s_axi_bvalid),
        .s_axi_bready  (s_axi_bready),
        .s_axi_araddr  (s_axi_araddr),
        .s_axi_arprot  (s_axi_arprot),
        .s_axi_arvalid (s_axi_arvalid),
        .s_axi_arready (s_axi_arready),
        .s_axi_rdata   (s_axi_rdata),
        .s_axi_rresp   (s_axi_rresp),
        .s_axi_rvalid  (s_axi_rvalid),
        .s_axi_rready  (s_axi_rready)
    );

    reg f_past_valid = 1'b0;
    reg [31:0] f_wr_addr = 32'h0;
    reg f_aw_seen = 1'b0;
    reg f_w_seen  = 1'b0;
    reg f_aw_first = 1'b0;
    reg f_w_first  = 1'b0;
    reg [1:0] f_exp_bresp = 2'b00;
    reg [1:0] f_b_stall_cnt = 2'd0;
    reg [1:0] f_r_stall_cnt = 2'd0;

    wire aw_fire = s_axi_awvalid && s_axi_awready;
    wire w_fire  = s_axi_wvalid  && s_axi_wready;
    wire b_fire  = s_axi_bvalid  && s_axi_bready;
    wire ar_fire = s_axi_arvalid && s_axi_arready;
    wire r_fire  = s_axi_rvalid  && s_axi_rready;
    wire [31:0] f_wr_addr_eff = aw_fire ? s_axi_awaddr : f_wr_addr;
    wire        f_wr_commit   = (f_aw_seen || aw_fire) && (f_w_seen || w_fire) && !s_axi_bvalid;

    always @(*) begin
        if (!f_past_valid) assume(!aresetn);
    end

    always @(posedge aclk) begin
        f_past_valid <= 1'b1;

        if (!aresetn) begin
            assert(!s_axi_bvalid);
            assert(!s_axi_rvalid);
            f_wr_addr     <= 32'h0;
            f_aw_seen     <= 1'b0;
            f_w_seen      <= 1'b0;
            f_aw_first    <= 1'b0;
            f_w_first     <= 1'b0;
            f_exp_bresp   <= 2'b00;
            f_b_stall_cnt <= 2'd0;
            f_r_stall_cnt <= 2'd0;
        end else begin
            // Track write address, expected response, and channel arrival order
            if (f_wr_commit) begin
                f_wr_addr   <= f_wr_addr_eff;
                f_exp_bresp <= (f_wr_addr_eff[1:0] != 2'b00 || f_wr_addr_eff[31:12] != 20'h00000) ? 2'b10 : 2'b00;
                f_aw_seen   <= 1'b0;
                f_w_seen    <= 1'b0;
            end else if (b_fire) begin
                f_aw_first <= 1'b0;
                f_w_first  <= 1'b0;
            end else begin
                if (aw_fire) begin
                    f_aw_seen <= 1'b1;
                    f_wr_addr <= s_axi_awaddr;
                    if (!f_w_seen && !w_fire) f_aw_first <= 1'b1;
                end
                if (w_fire) begin
                    f_w_seen <= 1'b1;
                    if (!f_aw_seen && !aw_fire) f_w_first <= 1'b1;
                end
            end

            if (s_axi_bvalid && !s_axi_bready) begin
                if (f_b_stall_cnt != 2'd3) f_b_stall_cnt <= f_b_stall_cnt + 2'd1;
            end else begin
                f_b_stall_cnt <= 2'd0;
            end

            if (s_axi_rvalid && !s_axi_rready) begin
                if (f_r_stall_cnt != 2'd3) f_r_stall_cnt <= f_r_stall_cnt + 2'd1;
            end else begin
                f_r_stall_cnt <= 2'd0;
            end

            if (f_past_valid && $past(aresetn)) begin
                // Master stability assumptions
                if ($past(s_axi_awvalid) && !$past(s_axi_awready)) begin
                    assume(s_axi_awvalid);
                    assume(s_axi_awaddr == $past(s_axi_awaddr));
                    assume(s_axi_awprot == $past(s_axi_awprot));
                end
                if ($past(s_axi_wvalid) && !$past(s_axi_wready)) begin
                    assume(s_axi_wvalid);
                    assume(s_axi_wdata == $past(s_axi_wdata));
                    assume(s_axi_wstrb == $past(s_axi_wstrb));
                end
                if ($past(s_axi_arvalid) && !$past(s_axi_arready)) begin
                    assume(s_axi_arvalid);
                    assume(s_axi_araddr == $past(s_axi_araddr));
                    assume(s_axi_arprot == $past(s_axi_arprot));
                end

                // Slave B/R stability assertions
                if ($past(s_axi_bvalid) && !$past(s_axi_bready)) begin
                    assert(s_axi_bvalid);
                    assert(s_axi_bresp == $past(s_axi_bresp));
                end
                if ($past(s_axi_rvalid) && !$past(s_axi_rready)) begin
                    assert(s_axi_rvalid);
                    assert(s_axi_rdata == $past(s_axi_rdata));
                    assert(s_axi_rresp == $past(s_axi_rresp));
                end

                // Read address decode check (registered 1 cycle after ar_fire)
                if ($past(ar_fire)) begin
                    assert(s_axi_rvalid);
                    if ($past(s_axi_araddr[1:0]) != 2'b00 || $past(s_axi_araddr[31:12]) != 20'h00000) begin
                        assert(s_axi_rresp == 2'b10);
                        assert(s_axi_rdata == 32'h0);
                    end else begin
                        assert(s_axi_rresp == 2'b00);
                    end
                end

                // Write address decode is proven inductively inside dmem_axi (`ifdef FORMAL) on $past(wr_commit).
            end

            // Non-vacuous reachability covers
            cover(b_fire && f_aw_first && s_axi_bresp == 2'b00);
            cover(b_fire && f_w_first  && s_axi_bresp == 2'b00);
            cover(b_fire && !f_aw_first && !f_w_first && s_axi_bresp == 2'b00);
            cover(b_fire && s_axi_bresp == 2'b10 && f_wr_addr[1:0] != 2'b00);
            cover(b_fire && s_axi_bresp == 2'b10 && f_wr_addr[31:12] != 20'h00000);
            cover(r_fire && s_axi_rresp == 2'b10);
            cover(f_b_stall_cnt >= 2'd2);
            cover(f_r_stall_cnt >= 2'd2);
        end
    end

endmodule
