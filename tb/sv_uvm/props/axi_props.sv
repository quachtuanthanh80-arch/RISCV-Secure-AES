`timescale 1ns/1ps

module axi_props #(
    parameter int ADDR_WIDTH = 32,
    parameter int DATA_WIDTH = 32
)(
    input logic                    aclk,
    input logic                    aresetn,
    input logic [ADDR_WIDTH-1:0]   s_axi_awaddr,
    input logic                    s_axi_awvalid,
    input logic                    s_axi_awready,
    input logic [DATA_WIDTH-1:0]   s_axi_wdata,
    input logic [(DATA_WIDTH/8)-1:0] s_axi_wstrb,
    input logic                    s_axi_wvalid,
    input logic                    s_axi_wready,
    input logic [1:0]              s_axi_bresp,
    input logic                    s_axi_bvalid,
    input logic                    s_axi_bready,
    input logic [ADDR_WIDTH-1:0]   s_axi_araddr,
    input logic                    s_axi_arvalid,
    input logic                    s_axi_arready,
    input logic [DATA_WIDTH-1:0]   s_axi_rdata,
    input logic [1:0]              s_axi_rresp,
    input logic                    s_axi_rvalid,
    input logic                    s_axi_rready
);

    // -------------------------------------------------------------
    // AMBA AXI4-Lite Protocol Invariants (A3.2.1 Handshake Stability)
    // -------------------------------------------------------------

    // 1. AW Channel Stability: once AWVALID is asserted, it must remain HIGH
    //    and AWADDR must remain stable until AWREADY is asserted.
    property p_aw_stable;
        @(posedge aclk) disable iff (!aresetn)
        (s_axi_awvalid && !s_axi_awready) |=> (s_axi_awvalid && $stable(s_axi_awaddr));
    endproperty
    assert_aw_stable: assert property (p_aw_stable)
        else $error("[SVA-FAIL] AXI AW Channel: AWVALID dropped or AWADDR changed before AWREADY!");

    // 2. W Channel Stability: once WVALID is asserted, it must remain HIGH
    //    and WDATA/WSTRB must remain stable until WREADY is asserted.
    property p_w_stable;
        @(posedge aclk) disable iff (!aresetn)
        (s_axi_wvalid && !s_axi_wready) |=> (s_axi_wvalid && $stable(s_axi_wdata) && $stable(s_axi_wstrb));
    endproperty
    assert_w_stable: assert property (p_w_stable)
        else $error("[SVA-FAIL] AXI W Channel: WVALID dropped or WDATA/WSTRB changed before WREADY!");

    // 3. AR Channel Stability: once ARVALID is asserted, it must remain HIGH
    //    and ARADDR must remain stable until ARREADY is asserted.
    property p_ar_stable;
        @(posedge aclk) disable iff (!aresetn)
        (s_axi_arvalid && !s_axi_arready) |=> (s_axi_arvalid && $stable(s_axi_araddr));
    endproperty
    assert_ar_stable: assert property (p_ar_stable)
        else $error("[SVA-FAIL] AXI AR Channel: ARVALID dropped or ARADDR changed before ARREADY!");

    // 4. B Channel Stability: once BVALID is asserted, it must remain HIGH
    //    and BRESP must remain stable until BREADY is asserted.
    property p_b_stable;
        @(posedge aclk) disable iff (!aresetn)
        (s_axi_bvalid && !s_axi_bready) |=> (s_axi_bvalid && $stable(s_axi_bresp));
    endproperty
    assert_b_stable: assert property (p_b_stable)
        else $error("[SVA-FAIL] AXI B Channel: BVALID dropped or BRESP changed before BREADY!");

    // 5. R Channel Stability: once RVALID is asserted, it must remain HIGH
    //    and RDATA/RRESP must remain stable until RREADY is asserted.
    property p_r_stable;
        @(posedge aclk) disable iff (!aresetn)
        (s_axi_rvalid && !s_axi_rready) |=> (s_axi_rvalid && $stable(s_axi_rdata) && $stable(s_axi_rresp));
    endproperty
    assert_r_stable: assert property (p_r_stable)
        else $error("[SVA-FAIL] AXI R Channel: RVALID dropped or RDATA/RRESP changed before RREADY!");

    // 6. Write Response Rule: every accepted write handshake must lead to a B response
    property p_write_produces_b;
        @(posedge aclk) disable iff (!aresetn)
        (s_axi_awvalid && s_axi_awready && s_axi_wvalid && s_axi_wready) |-> ##[0:10] (s_axi_bvalid);
    endproperty
    assert_write_produces_b: assert property (p_write_produces_b)
        else $error("[SVA-FAIL] AXI Write Handshake completed without BVALID within 10 cycles!");

    // -------------------------------------------------------------
    // Cover Properties for Protocol Scenarios
    // -------------------------------------------------------------
    cov_aw_handshake: cover property (
        @(posedge aclk) disable iff (!aresetn) s_axi_awvalid && s_axi_awready
    );

    cov_w_handshake: cover property (
        @(posedge aclk) disable iff (!aresetn) s_axi_wvalid && s_axi_wready
    );

    cov_b_okay: cover property (
        @(posedge aclk) disable iff (!aresetn) s_axi_bvalid && s_axi_bready && (s_axi_bresp == 2'b00)
    );

    cov_b_slverr: cover property (
        @(posedge aclk) disable iff (!aresetn) s_axi_bvalid && s_axi_bready && (s_axi_bresp == 2'b10)
    );

    cov_ar_handshake: cover property (
        @(posedge aclk) disable iff (!aresetn) s_axi_arvalid && s_axi_arready
    );

    cov_r_okay: cover property (
        @(posedge aclk) disable iff (!aresetn) s_axi_rvalid && s_axi_rready && (s_axi_rresp == 2'b00)
    );

    cov_r_slverr: cover property (
        @(posedge aclk) disable iff (!aresetn) s_axi_rvalid && s_axi_rready && (s_axi_rresp == 2'b10)
    );

    cov_aw_w_simultaneous: cover property (
        @(posedge aclk) disable iff (!aresetn) s_axi_awvalid && s_axi_wvalid
    );

    // Hit tracking for simulators (e.g. xsim) that ignore concurrent cover property statements
    bit hit_cov_aw_handshake;
    bit hit_cov_w_handshake;
    bit hit_cov_b_okay;
    bit hit_cov_b_slverr;
    bit hit_cov_ar_handshake;
    bit hit_cov_r_okay;
    bit hit_cov_r_slverr;
    bit hit_cov_aw_w_simultaneous;

    always_ff @(posedge aclk) begin
        if (!aresetn) begin
            // Sticky hit tracking survives resets to record overall simulation coverage
        end else begin
            if (s_axi_awvalid && s_axi_awready) hit_cov_aw_handshake <= 1'b1;
            if (s_axi_wvalid && s_axi_wready)   hit_cov_w_handshake <= 1'b1;
            if (s_axi_bvalid && s_axi_bready && (s_axi_bresp == 2'b00)) hit_cov_b_okay <= 1'b1;
            if (s_axi_bvalid && s_axi_bready && (s_axi_bresp == 2'b10)) hit_cov_b_slverr <= 1'b1;
            if (s_axi_arvalid && s_axi_arready) hit_cov_ar_handshake <= 1'b1;
            if (s_axi_rvalid && s_axi_rready && (s_axi_rresp == 2'b00)) hit_cov_r_okay <= 1'b1;
            if (s_axi_rvalid && s_axi_rready && (s_axi_rresp == 2'b10)) hit_cov_r_slverr <= 1'b1;
            if (s_axi_awvalid && s_axi_wvalid)  hit_cov_aw_w_simultaneous <= 1'b1;
        end
    end

    final begin
        $display("[COVER_REPORT] axi_props.cov_aw_handshake = %s", hit_cov_aw_handshake ? "HIT" : "UNHIT");
        $display("[COVER_REPORT] axi_props.cov_w_handshake = %s", hit_cov_w_handshake ? "HIT" : "UNHIT");
        $display("[COVER_REPORT] axi_props.cov_b_okay = %s", hit_cov_b_okay ? "HIT" : "UNHIT");
        $display("[COVER_REPORT] axi_props.cov_b_slverr = %s", hit_cov_b_slverr ? "HIT" : "UNHIT");
        $display("[COVER_REPORT] axi_props.cov_ar_handshake = %s", hit_cov_ar_handshake ? "HIT" : "UNHIT");
        $display("[COVER_REPORT] axi_props.cov_r_okay = %s", hit_cov_r_okay ? "HIT" : "UNHIT");
        $display("[COVER_REPORT] axi_props.cov_r_slverr = %s", hit_cov_r_slverr ? "HIT" : "UNHIT");
        $display("[COVER_REPORT] axi_props.cov_aw_w_simultaneous = %s", hit_cov_aw_w_simultaneous ? "HIT" : "UNHIT");
    end

endmodule
