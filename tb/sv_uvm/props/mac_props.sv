`timescale 1ns/1ps

module mac_props #(
    parameter int OUT_WIDTH = 16
)(
    input logic                    clk,
    input logic                    rst_n,
    input logic                    start,
    input logic                    valid_d1,
    input logic                    valid_d1_n,
    input logic                    valid_d2,
    input logic                    valid_d2_n,
    input logic                    valid_d3,
    input logic                    valid_d3_n,
    input logic                    valid,
    input logic                    fault_detected,
    input logic                    rollback,
    input logic                    shadow_acc_corrupted,
    input logic signed [OUT_WIDTH-1:0] out,
    input logic signed [OUT_WIDTH-1:0] shadow_accumulator
);

    // 1. Dual-Rail Complementary Control Path Integrity (ISO 26262 ASIL D):
    // In every active cycle, valid and valid_n must remain strictly complementary.
    property p_dual_rail_1;
        @(posedge clk) disable iff (!rst_n)
        1'b1 |-> (valid_d1 != valid_d1_n);
    endproperty
    assert_dual_rail_1: assert property (p_dual_rail_1)
        else $error("[SVA-FAIL] Secure MAC: Dual-rail control violation at Stage 1 (valid_d1 == valid_d1_n)!");

    property p_dual_rail_2;
        @(posedge clk) disable iff (!rst_n)
        1'b1 |-> (valid_d2 != valid_d2_n);
    endproperty
    assert_dual_rail_2: assert property (p_dual_rail_2)
        else $error("[SVA-FAIL] Secure MAC: Dual-rail control violation at Stage 2 (valid_d2 == valid_d2_n)!");

    property p_dual_rail_3;
        @(posedge clk) disable iff (!rst_n)
        1'b1 |-> (valid_d3 != valid_d3_n);
    endproperty
    assert_dual_rail_3: assert property (p_dual_rail_3)
        else $error("[SVA-FAIL] Secure MAC: Dual-rail control violation at Stage 3 (valid_d3 == valid_d3_n)!");

    // 2. Rollback Invariants:
    // Any assertion of rollback strictly implies fault_detected is active.
    property p_rollback_implies_fault;
        @(posedge clk) disable iff (!rst_n)
        rollback |-> fault_detected;
    endproperty
    assert_rollback_implies_fault: assert property (p_rollback_implies_fault)
        else $error("[SVA-FAIL] Secure MAC: Rollback asserted without fault_detected!");

    // When valid and rollback are active without shadow corruption,
    // output must equal the intact shadow accumulator checkpoint.
    property p_rollback_restores_shadow;
        @(posedge clk) disable iff (!rst_n)
        (valid && rollback && !shadow_acc_corrupted) |-> (out == shadow_accumulator);
    endproperty
    assert_rollback_restores_shadow: assert property (p_rollback_restores_shadow)
        else $error("[SVA-FAIL] Secure MAC: Rollback output mismatch against shadow accumulator!");

    // Nominal operation: when no fault is detected, rollback must be 0.
    property p_nominal_no_rollback;
        @(posedge clk) disable iff (!rst_n)
        (valid && !fault_detected) |-> (!rollback);
    endproperty
    assert_nominal_no_rollback: assert property (p_nominal_no_rollback)
        else $error("[SVA-FAIL] Secure MAC: Spurious rollback during fault-free operation!");

    // -------------------------------------------------------------
    // Cover Properties for Secure MAC Scenarios
    // -------------------------------------------------------------
    cov_mac_start: cover property (
        @(posedge clk) disable iff (!rst_n) start
    );

    cov_mac_valid_nominal: cover property (
        @(posedge clk) disable iff (!rst_n) valid && !fault_detected && !rollback
    );

    cov_mac_fault_detected: cover property (
        @(posedge clk) disable iff (!rst_n) fault_detected
    );

    cov_mac_rollback_active: cover property (
        @(posedge clk) disable iff (!rst_n) valid && rollback
    );

    // Hit tracking for simulators (e.g. xsim) that ignore concurrent cover property statements
    bit hit_cov_mac_start;
    bit hit_cov_mac_valid_nominal;
    bit hit_cov_mac_fault_detected;
    bit hit_cov_mac_rollback_active;

    always_ff @(posedge clk) begin
        if (rst_n) begin
            if (start) hit_cov_mac_start <= 1'b1;
            if (valid && !fault_detected && !rollback) hit_cov_mac_valid_nominal <= 1'b1;
            if (fault_detected) hit_cov_mac_fault_detected <= 1'b1;
            if (valid && rollback) hit_cov_mac_rollback_active <= 1'b1;
        end
    end

    final begin
        $display("[COVER_REPORT] mac_props.cov_mac_start = %s", hit_cov_mac_start ? "HIT" : "UNHIT");
        $display("[COVER_REPORT] mac_props.cov_mac_valid_nominal = %s", hit_cov_mac_valid_nominal ? "HIT" : "UNHIT");
        $display("[COVER_REPORT] mac_props.cov_mac_fault_detected = %s", hit_cov_mac_fault_detected ? "HIT" : "UNHIT");
        $display("[COVER_REPORT] mac_props.cov_mac_rollback_active = %s", hit_cov_mac_rollback_active ? "HIT" : "UNHIT");
    end

endmodule
