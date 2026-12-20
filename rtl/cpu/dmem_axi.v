`timescale 1ns/1ps

module dmem_axi #(
    parameter integer C_S_AXI_DATA_WIDTH = 32,
    parameter integer C_S_AXI_ADDR_WIDTH = 32
)(
    input  wire                                 aclk,
    input  wire                                 aresetn,

    input  wire [C_S_AXI_ADDR_WIDTH-1:0]        s_axi_awaddr,
    input  wire [2:0]                           s_axi_awprot,
    input  wire                                 s_axi_awvalid,
    output wire                                 s_axi_awready,

    input  wire [C_S_AXI_DATA_WIDTH-1:0]        s_axi_wdata,
    input  wire [(C_S_AXI_DATA_WIDTH/8)-1:0]    s_axi_wstrb,
    input  wire                                 s_axi_wvalid,
    output wire                                 s_axi_wready,

    output wire [1:0]                           s_axi_bresp,
    output wire                                 s_axi_bvalid,
    input  wire                                 s_axi_bready,

    input  wire [C_S_AXI_ADDR_WIDTH-1:0]        s_axi_araddr,
    input  wire [2:0]                           s_axi_arprot,
    input  wire                                 s_axi_arvalid,
    output wire                                 s_axi_arready,

    output wire [C_S_AXI_DATA_WIDTH-1:0]        s_axi_rdata,
    output wire [1:0]                           s_axi_rresp,
    output wire                                 s_axi_rvalid,
    input  wire                                 s_axi_rready
);

    localparam [1:0] AXI_RESP_OKAY   = 2'b00;
    localparam [1:0] AXI_RESP_SLVERR = 2'b10;

    // Registered Write Channel (independent AW / W capture)
    reg                              aw_latched_q;
    reg                              w_latched_q;
    reg  [C_S_AXI_ADDR_WIDTH-1:0]    awaddr_q;
    reg  [C_S_AXI_DATA_WIDTH-1:0]    wdata_q;
    reg  [(C_S_AXI_DATA_WIDTH/8)-1:0] wstrb_q;
    reg                              bvalid_q;
    reg  [1:0]                       bresp_q;

    // Registered Read Channel
    reg                              rvalid_q;
    reg  [1:0]                       rresp_q;
    reg  [C_S_AXI_DATA_WIDTH-1:0]    rdata_q;

    assign s_axi_awready = !aw_latched_q && !bvalid_q;
    assign s_axi_wready  = !w_latched_q  && !bvalid_q;
    assign s_axi_bvalid  = bvalid_q;
    assign s_axi_bresp   = bresp_q;

    assign s_axi_arready = !rvalid_q;
    assign s_axi_rvalid  = rvalid_q;
    assign s_axi_rresp   = rresp_q;
    assign s_axi_rdata   = rdata_q;

    wire aw_fire = s_axi_awvalid && s_axi_awready;
    wire w_fire  = s_axi_wvalid  && s_axi_wready;
    wire ar_fire = s_axi_arvalid && s_axi_arready;

    wire wr_commit = (aw_latched_q || aw_fire) && (w_latched_q || w_fire) && !bvalid_q;

    wire [C_S_AXI_ADDR_WIDTH-1:0]    eff_awaddr = aw_latched_q ? awaddr_q : s_axi_awaddr;
    wire [C_S_AXI_DATA_WIDTH-1:0]    eff_wdata  = w_latched_q  ? wdata_q  : s_axi_wdata;
    wire [(C_S_AXI_DATA_WIDTH/8)-1:0] eff_wstrb = w_latched_q  ? wstrb_q  : s_axi_wstrb;

    // 4KB DMEM range: 0x0000_0000 .. 0x0000_0FFF, word-aligned
    wire wr_addr_ok = (eff_awaddr[1:0] == 2'b00) && (eff_awaddr[31:12] == 20'h00000);
    wire rd_addr_ok = (s_axi_araddr[1:0] == 2'b00) && (s_axi_araddr[31:12] == 20'h00000);

    wire [31:0] mem_rd_data;
    wire        mem_we = wr_commit && wr_addr_ok;

    dmem #(
        .MEM_WORDS(1024)
    ) u_ram (
        .clk   (aclk),
        .we    (mem_we),
        .wstrb (eff_wstrb),
        .waddr (eff_awaddr),
        .raddr (s_axi_araddr),
        .wd    (eff_wdata),
        .rd    (mem_rd_data)
    );

    always @(posedge aclk or negedge aresetn) begin
        if (!aresetn) begin
            aw_latched_q <= 1'b0;
            w_latched_q  <= 1'b0;
            awaddr_q     <= {C_S_AXI_ADDR_WIDTH{1'b0}};
            wdata_q      <= {C_S_AXI_DATA_WIDTH{1'b0}};
            wstrb_q      <= {(C_S_AXI_DATA_WIDTH/8){1'b0}};
            bvalid_q     <= 1'b0;
            bresp_q      <= AXI_RESP_OKAY;
            rvalid_q     <= 1'b0;
            rresp_q      <= AXI_RESP_OKAY;
            rdata_q      <= {C_S_AXI_DATA_WIDTH{1'b0}};
        end else begin
            // Write response handshake
            if (bvalid_q && s_axi_bready) begin
                bvalid_q <= 1'b0;
            end

            // Independent AW / W latching & commit
            if (wr_commit) begin
                aw_latched_q <= 1'b0;
                w_latched_q  <= 1'b0;
                bvalid_q     <= 1'b1;
                bresp_q      <= wr_addr_ok ? AXI_RESP_OKAY : AXI_RESP_SLVERR;
            end else begin
                if (aw_fire) begin
                    aw_latched_q <= 1'b1;
                    awaddr_q     <= s_axi_awaddr;
                end
                if (w_fire) begin
                    w_latched_q <= 1'b1;
                    wdata_q     <= s_axi_wdata;
                    wstrb_q     <= s_axi_wstrb;
                end
            end

            // Read handshake & registered response
            if (rvalid_q && s_axi_rready) begin
                rvalid_q <= 1'b0;
            end else if (ar_fire) begin
                rvalid_q <= 1'b1;
                rresp_q  <= rd_addr_ok ? AXI_RESP_OKAY : AXI_RESP_SLVERR;
                rdata_q  <= rd_addr_ok ? mem_rd_data : {C_S_AXI_DATA_WIDTH{1'b0}};
            end
        end
    end

    wire _unused_prot = &{1'b0, s_axi_awprot, s_axi_arprot};

`ifdef FORMAL
    reg f_dmem_pv = 1'b0;
    always @(posedge aclk) begin
        f_dmem_pv <= 1'b1;
        if (f_dmem_pv && aresetn && $past(aresetn)) begin
            if ($past(wr_commit)) begin
                assert(s_axi_bvalid);
                assert(s_axi_bresp == ($past(wr_addr_ok) ? AXI_RESP_OKAY : AXI_RESP_SLVERR));
            end
        end
    end
`endif

endmodule
