`timescale 1ns/1ps
module axi_interconnect_1m2s #(
    parameter integer C_AXI_ADDR_WIDTH = 32,
    parameter integer C_AXI_DATA_WIDTH = 32
)(
    input  wire                             aclk,
    input  wire                             aresetn,

    input  wire [C_AXI_ADDR_WIDTH-1:0]      s_axi_awaddr,
    input  wire [2:0]                       s_axi_awprot,
    input  wire                             s_axi_awvalid,
    output wire                             s_axi_awready,
    input  wire [C_AXI_DATA_WIDTH-1:0]      s_axi_wdata,
    input  wire [(C_AXI_DATA_WIDTH/8)-1:0]  s_axi_wstrb,
    input  wire                             s_axi_wvalid,
    output wire                             s_axi_wready,
    output wire [1:0]                       s_axi_bresp,
    output wire                             s_axi_bvalid,
    input  wire                             s_axi_bready,
    input  wire [C_AXI_ADDR_WIDTH-1:0]      s_axi_araddr,
    input  wire [2:0]                       s_axi_arprot,
    input  wire                             s_axi_arvalid,
    output wire                             s_axi_arready,
    output wire [C_AXI_DATA_WIDTH-1:0]      s_axi_rdata,
    output wire [1:0]                       s_axi_rresp,
    output wire                             s_axi_rvalid,
    input  wire                             s_axi_rready,

    // Slave 0 Port: Data RAM (0x0000_xxxx)
    output wire [C_AXI_ADDR_WIDTH-1:0]      m0_axi_awaddr,
    output wire [2:0]                       m0_axi_awprot,
    output wire                             m0_axi_awvalid,
    input  wire                             m0_axi_awready,
    output wire [C_AXI_DATA_WIDTH-1:0]      m0_axi_wdata,
    output wire [(C_AXI_DATA_WIDTH/8)-1:0]  m0_axi_wstrb,
    output wire                             m0_axi_wvalid,
    input  wire                             m0_axi_wready,
    input  wire [1:0]                       m0_axi_bresp,
    input  wire                             m0_axi_bvalid,
    output wire                             m0_axi_bready,

    output wire [C_AXI_ADDR_WIDTH-1:0]      m0_axi_araddr,
    output wire [2:0]                       m0_axi_arprot,
    output wire                             m0_axi_arvalid,
    input  wire                             m0_axi_arready,
    input  wire [C_AXI_DATA_WIDTH-1:0]      m0_axi_rdata,
    input  wire [1:0]                       m0_axi_rresp,
    input  wire                             m0_axi_rvalid,
    output wire                             m0_axi_rready,

    // Slave 1 Port: AES-256 Accelerator (0x8000_xxxx)
    output wire [C_AXI_ADDR_WIDTH-1:0]      m1_axi_awaddr,
    output wire [2:0]                       m1_axi_awprot,
    output wire                             m1_axi_awvalid,
    input  wire                             m1_axi_awready,
    output wire [C_AXI_DATA_WIDTH-1:0]      m1_axi_wdata,
    output wire [(C_AXI_DATA_WIDTH/8)-1:0]  m1_axi_wstrb,
    output wire                             m1_axi_wvalid,
    input  wire                             m1_axi_wready,
    input  wire [1:0]                       m1_axi_bresp,
    input  wire                             m1_axi_bvalid,
    output wire                             m1_axi_bready,

    output wire [C_AXI_ADDR_WIDTH-1:0]      m1_axi_araddr,
    output wire [2:0]                       m1_axi_arprot,
    output wire                             m1_axi_arvalid,
    input  wire                             m1_axi_arready,
    input  wire [C_AXI_DATA_WIDTH-1:0]      m1_axi_rdata,
    input  wire [1:0]                       m1_axi_rresp,
    input  wire                             m1_axi_rvalid,
    output wire                             m1_axi_rready
);

    localparam [1:0] AXI_RESP_DECERR = 2'b11;
    localparam [1:0] TGT_S0          = 2'b00;
    localparam [1:0] TGT_S1          = 2'b01;
    localparam [1:0] TGT_DECERR      = 2'b10;

    // Registered Write Transaction Tracker
    reg       wr_active_q;
    reg [1:0] wr_target_q;
    reg       wr_aw_done_q;
    reg       wr_w_done_q;
    reg       bvalid_decerr_q;

    // Registered Read Transaction Tracker
    reg       rd_active_q;
    reg [1:0] rd_target_q;
    reg       rd_ar_done_q;
    reg       rvalid_decerr_q;

    wire [1:0] wr_sel_comb = (s_axi_awaddr[31:16] == 16'h0000) ? TGT_S0 :
                             (s_axi_awaddr[31:16] == 16'h8000) ? TGT_S1 : TGT_DECERR;

    wire [1:0] rd_sel_comb = (s_axi_araddr[31:16] == 16'h0000) ? TGT_S0 :
                             (s_axi_araddr[31:16] == 16'h8000) ? TGT_S1 : TGT_DECERR;

    wire [1:0] wr_tgt_eff = wr_active_q ? wr_target_q : wr_sel_comb;
    wire       wr_can_route = wr_active_q || s_axi_awvalid;

    assign m0_axi_awaddr  = s_axi_awaddr;
    assign m0_axi_awprot  = s_axi_awprot;
    assign m0_axi_awvalid = wr_can_route && !wr_aw_done_q && (wr_tgt_eff == TGT_S0) && s_axi_awvalid;
    assign m0_axi_wdata   = s_axi_wdata;
    assign m0_axi_wstrb   = s_axi_wstrb;
    assign m0_axi_wvalid  = wr_can_route && !wr_w_done_q  && (wr_tgt_eff == TGT_S0) && s_axi_wvalid;
    assign m0_axi_bready  = wr_active_q  && (wr_target_q == TGT_S0) && s_axi_bready;

    assign m1_axi_awaddr  = s_axi_awaddr;
    assign m1_axi_awprot  = s_axi_awprot;
    assign m1_axi_awvalid = wr_can_route && !wr_aw_done_q && (wr_tgt_eff == TGT_S1) && s_axi_awvalid;
    assign m1_axi_wdata   = s_axi_wdata;
    assign m1_axi_wstrb   = s_axi_wstrb;
    assign m1_axi_wvalid  = wr_can_route && !wr_w_done_q  && (wr_tgt_eff == TGT_S1) && s_axi_wvalid;
    assign m1_axi_bready  = wr_active_q  && (wr_target_q == TGT_S1) && s_axi_bready;

    wire decerr_awready = !wr_aw_done_q && !bvalid_decerr_q;
    wire decerr_wready  = !wr_w_done_q  && !bvalid_decerr_q;

    assign s_axi_awready = (!wr_can_route || wr_aw_done_q) ? 1'b0 :
                           (wr_tgt_eff == TGT_S0) ? m0_axi_awready :
                           (wr_tgt_eff == TGT_S1) ? m1_axi_awready : decerr_awready;

    assign s_axi_wready  = (!wr_can_route || wr_w_done_q) ? 1'b0 :
                           (wr_tgt_eff == TGT_S0) ? m0_axi_wready :
                           (wr_tgt_eff == TGT_S1) ? m1_axi_wready : decerr_wready;

    assign s_axi_bvalid  = !wr_active_q ? 1'b0 :
                           (wr_target_q == TGT_S0) ? m0_axi_bvalid :
                           (wr_target_q == TGT_S1) ? m1_axi_bvalid : bvalid_decerr_q;

    assign s_axi_bresp   = (wr_target_q == TGT_S0) ? m0_axi_bresp :
                           (wr_target_q == TGT_S1) ? m1_axi_bresp : AXI_RESP_DECERR;

    // Read Routing
    wire [1:0] rd_tgt_eff   = rd_active_q ? rd_target_q : rd_sel_comb;
    wire       rd_can_route = rd_active_q || s_axi_arvalid;

    assign m0_axi_araddr  = s_axi_araddr;
    assign m0_axi_arprot  = s_axi_arprot;
    assign m0_axi_arvalid = rd_can_route && !rd_ar_done_q && (rd_tgt_eff == TGT_S0) && s_axi_arvalid;
    assign m0_axi_rready  = rd_active_q  && (rd_target_q == TGT_S0) && s_axi_rready;

    assign m1_axi_araddr  = s_axi_araddr;
    assign m1_axi_arprot  = s_axi_arprot;
    assign m1_axi_arvalid = rd_can_route && !rd_ar_done_q && (rd_tgt_eff == TGT_S1) && s_axi_arvalid;
    assign m1_axi_rready  = rd_active_q  && (rd_target_q == TGT_S1) && s_axi_rready;

    wire decerr_arready = !rd_ar_done_q && !rvalid_decerr_q;

    assign s_axi_arready = (!rd_can_route || rd_ar_done_q) ? 1'b0 :
                           (rd_tgt_eff == TGT_S0) ? m0_axi_arready :
                           (rd_tgt_eff == TGT_S1) ? m1_axi_arready : decerr_arready;

    assign s_axi_rvalid  = !rd_active_q ? 1'b0 :
                           (rd_target_q == TGT_S0) ? m0_axi_rvalid :
                           (rd_target_q == TGT_S1) ? m1_axi_rvalid : rvalid_decerr_q;

    assign s_axi_rdata   = (rd_target_q == TGT_S0) ? m0_axi_rdata :
                           (rd_target_q == TGT_S1) ? m1_axi_rdata : {C_AXI_DATA_WIDTH{1'b0}};

    assign s_axi_rresp   = (rd_target_q == TGT_S0) ? m0_axi_rresp :
                           (rd_target_q == TGT_S1) ? m1_axi_rresp : AXI_RESP_DECERR;

    wire s_aw_fire = s_axi_awvalid && s_axi_awready;
    wire s_w_fire  = s_axi_wvalid  && s_axi_wready;
    wire s_b_fire  = s_axi_bvalid  && s_axi_bready;
    wire s_ar_fire = s_axi_arvalid && s_axi_arready;
    wire s_r_fire  = s_axi_rvalid  && s_axi_rready;

    always @(posedge aclk or negedge aresetn) begin
        if (!aresetn) begin
            wr_active_q     <= 1'b0;
            wr_target_q     <= TGT_S0;
            wr_aw_done_q    <= 1'b0;
            wr_w_done_q     <= 1'b0;
            bvalid_decerr_q <= 1'b0;
            rd_active_q     <= 1'b0;
            rd_target_q     <= TGT_S0;
            rd_ar_done_q    <= 1'b0;
            rvalid_decerr_q <= 1'b0;
        end else begin
            // Write tracker
            if (s_b_fire) begin
                wr_active_q     <= 1'b0;
                wr_aw_done_q    <= 1'b0;
                wr_w_done_q     <= 1'b0;
                bvalid_decerr_q <= 1'b0;
            end else begin
                if (!wr_active_q && (s_aw_fire || s_w_fire)) begin
                    wr_active_q  <= 1'b1;
                    wr_target_q  <= wr_sel_comb;
                    wr_aw_done_q <= s_aw_fire;
                    wr_w_done_q  <= s_w_fire;
                    if ((wr_sel_comb == TGT_DECERR) && s_aw_fire && s_w_fire) begin
                        bvalid_decerr_q <= 1'b1;
                    end
                end else if (wr_active_q) begin
                    if (s_aw_fire) wr_aw_done_q <= 1'b1;
                    if (s_w_fire)  wr_w_done_q  <= 1'b1;
                    if ((wr_target_q == TGT_DECERR) && !bvalid_decerr_q &&
                        (wr_aw_done_q || s_aw_fire) && (wr_w_done_q || s_w_fire)) begin
                        bvalid_decerr_q <= 1'b1;
                    end
                end
            end

            // Read tracker
            if (s_r_fire) begin
                rd_active_q     <= 1'b0;
                rd_ar_done_q    <= 1'b0;
                rvalid_decerr_q <= 1'b0;
            end else begin
                if (!rd_active_q && s_ar_fire) begin
                    rd_active_q  <= 1'b1;
                    rd_target_q  <= rd_sel_comb;
                    rd_ar_done_q <= 1'b1;
                    if (rd_sel_comb == TGT_DECERR) begin
                        rvalid_decerr_q <= 1'b1;
                    end
                end
            end
        end
    end

`ifndef SYNTHESIS
    axi_interconnect_sva #(
        .C_AXI_ADDR_WIDTH (C_AXI_ADDR_WIDTH),
        .C_AXI_DATA_WIDTH (C_AXI_DATA_WIDTH)
    ) u_xbar_sva (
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
        .s_axi_rready  (s_axi_rready),
        .m0_axi_awvalid(m0_axi_awvalid),
        .m0_axi_wvalid (m0_axi_wvalid),
        .m0_axi_arvalid(m0_axi_arvalid),
        .m1_axi_awvalid(m1_axi_awvalid),
        .m1_axi_wvalid (m1_axi_wvalid),
        .m1_axi_arvalid(m1_axi_arvalid)
    );
`endif

endmodule
