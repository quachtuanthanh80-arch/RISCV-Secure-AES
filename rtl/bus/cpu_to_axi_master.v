`timescale 1ns/1ps
module cpu_to_axi_master #(
    parameter integer C_M_AXI_ADDR_WIDTH = 32,
    parameter integer C_M_AXI_DATA_WIDTH = 32
)(
    input  wire                                 clk,
    input  wire                                 rst_n,

    input  wire [C_M_AXI_ADDR_WIDTH-1:0]        mem_addr,
    input  wire                                 mem_write,
    input  wire [C_M_AXI_DATA_WIDTH-1:0]        mem_wdata,
    input  wire [(C_M_AXI_DATA_WIDTH/8)-1:0]    mem_wstrb,
    input  wire                                 mem_valid,
    output reg                                  mem_ready,
    output reg  [C_M_AXI_DATA_WIDTH-1:0]        mem_rdata,

    output reg  [C_M_AXI_ADDR_WIDTH-1:0]        m_axi_awaddr,
    output wire [2:0]                           m_axi_awprot,
    output reg                                  m_axi_awvalid,
    input  wire                                 m_axi_awready,

    output reg  [C_M_AXI_DATA_WIDTH-1:0]        m_axi_wdata,
    output reg  [(C_M_AXI_DATA_WIDTH/8)-1:0]    m_axi_wstrb,
    output reg                                  m_axi_wvalid,
    input  wire                                 m_axi_wready,

    input  wire [1:0]                           m_axi_bresp,
    input  wire                                 m_axi_bvalid,
    output reg                                  m_axi_bready,

    output reg  [C_M_AXI_ADDR_WIDTH-1:0]        m_axi_araddr,
    output wire [2:0]                           m_axi_arprot,
    output reg                                  m_axi_arvalid,
    input  wire                                 m_axi_arready,

    input  wire [C_M_AXI_DATA_WIDTH-1:0]        m_axi_rdata,
    input  wire [1:0]                           m_axi_rresp,
    input  wire                                 m_axi_rvalid,
    output reg                                  m_axi_rready
);

    localparam [1:0] M_IDLE      = 2'b00;
    localparam [1:0] M_WR_ACTIVE = 2'b01;
    localparam [1:0] M_RD_ACTIVE = 2'b10;
    localparam [1:0] M_COMPLETE  = 2'b11;

    assign m_axi_awprot = 3'b001; // M-mode Privileged Data access (IHI 0022E)
    assign m_axi_arprot = 3'b001;

    reg [1:0] state_q;
    reg       aw_done_q;
    reg       w_done_q;
    reg       ar_done_q;

    wire aw_fire = m_axi_awvalid && m_axi_awready;
    wire w_fire  = m_axi_wvalid  && m_axi_wready;
    wire b_fire  = m_axi_bvalid  && m_axi_bready;
    wire ar_fire = m_axi_arvalid && m_axi_arready;
    wire r_fire  = m_axi_rvalid  && m_axi_rready;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state_q       <= M_IDLE;
            aw_done_q     <= 1'b0;
            w_done_q      <= 1'b0;
            ar_done_q     <= 1'b0;
            m_axi_awaddr  <= {C_M_AXI_ADDR_WIDTH{1'b0}};
            m_axi_awvalid <= 1'b0;
            m_axi_wdata   <= {C_M_AXI_DATA_WIDTH{1'b0}};
            m_axi_wstrb   <= {(C_M_AXI_DATA_WIDTH/8){1'b0}};
            m_axi_wvalid  <= 1'b0;
            m_axi_bready  <= 1'b0;
            m_axi_araddr  <= {C_M_AXI_ADDR_WIDTH{1'b0}};
            m_axi_arvalid <= 1'b0;
            m_axi_rready  <= 1'b0;
            mem_ready     <= 1'b0;
            mem_rdata     <= {C_M_AXI_DATA_WIDTH{1'b0}};
        end else begin
            case (state_q)
                M_IDLE: begin
                    mem_ready <= 1'b0;
                    mem_rdata <= {C_M_AXI_DATA_WIDTH{1'b0}};
                    aw_done_q <= 1'b0;
                    w_done_q  <= 1'b0;
                    ar_done_q <= 1'b0;
                    if (mem_valid) begin
                        if (mem_write) begin
                            m_axi_awaddr  <= mem_addr;
                            m_axi_awvalid <= 1'b1;
                            m_axi_wdata   <= mem_wdata;
                            m_axi_wstrb   <= mem_wstrb;
                            m_axi_wvalid  <= 1'b1;
                            m_axi_bready  <= 1'b1;
                            state_q       <= M_WR_ACTIVE;
                        end else begin
                            m_axi_araddr  <= mem_addr;
                            m_axi_arvalid <= 1'b1;
                            m_axi_rready  <= 1'b1;
                            state_q       <= M_RD_ACTIVE;
                        end
                    end
                end

                M_WR_ACTIVE: begin
                    if (aw_fire) begin
                        m_axi_awvalid <= 1'b0;
                        aw_done_q     <= 1'b1;
                    end
                    if (w_fire) begin
                        m_axi_wvalid <= 1'b0;
                        w_done_q     <= 1'b1;
                    end
                    if (b_fire && (aw_done_q || aw_fire) && (w_done_q || w_fire)) begin
                        m_axi_bready <= 1'b0;
                        mem_ready    <= 1'b1;
                        state_q      <= M_COMPLETE;
                    end
                end

                M_RD_ACTIVE: begin
                    if (ar_fire) begin
                        m_axi_arvalid <= 1'b0;
                        ar_done_q     <= 1'b1;
                    end
                    if (r_fire && (ar_done_q || ar_fire)) begin
                        m_axi_rready <= 1'b0;
                        mem_rdata    <= m_axi_rdata;
                        mem_ready    <= 1'b1;
                        state_q      <= M_COMPLETE;
                    end
                end

                M_COMPLETE: begin
                    mem_ready <= 1'b0;
                    mem_rdata <= {C_M_AXI_DATA_WIDTH{1'b0}};
                    state_q   <= M_IDLE;
                end

                default: begin
                    state_q       <= M_IDLE;
                    m_axi_awvalid <= 1'b0;
                    m_axi_wvalid  <= 1'b0;
                    m_axi_bready  <= 1'b0;
                    m_axi_arvalid <= 1'b0;
                    m_axi_rready  <= 1'b0;
                    mem_ready     <= 1'b0;
                end
            endcase
        end
    end

    wire _unused_resp = &{1'b0, m_axi_bresp, m_axi_rresp};

`ifdef FORMAL
    always @(*) begin
        if (rst_n) begin
            // Inductive FSM-output invariants for k-induction proof
            if (state_q == M_IDLE) begin
                assert(!m_axi_awvalid && !m_axi_wvalid && !m_axi_arvalid);
                assert(!m_axi_bready && !m_axi_rready && !mem_ready);
            end else if (state_q == M_WR_ACTIVE) begin
                assert(!m_axi_arvalid && !m_axi_rready && !mem_ready);
                assert(m_axi_bready);
                assert(m_axi_awvalid == !aw_done_q);
                assert(m_axi_wvalid  == !w_done_q);
            end else if (state_q == M_RD_ACTIVE) begin
                assert(!m_axi_awvalid && !m_axi_wvalid && !m_axi_bready && !mem_ready);
                assert(m_axi_rready);
                assert(m_axi_arvalid == !ar_done_q);
            end else if (state_q == M_COMPLETE) begin
                assert(!m_axi_awvalid && !m_axi_wvalid && !m_axi_arvalid);
                assert(!m_axi_bready && !m_axi_rready && mem_ready);
            end
        end
    end
`endif

`ifndef SYNTHESIS
    cpu_to_axi_master_sva #(
        .C_M_AXI_ADDR_WIDTH (C_M_AXI_ADDR_WIDTH),
        .C_M_AXI_DATA_WIDTH (C_M_AXI_DATA_WIDTH)
    ) u_bridge_sva (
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
`endif

endmodule
