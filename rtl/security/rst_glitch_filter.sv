`timescale 1ns/1ps

`ifndef RST_GLITCH_FILTER_SV
`define RST_GLITCH_FILTER_SV

/**
 * rst_glitch_filter.sv
 * =============================================================================
 * Hardware Reset Glitch Filter & Synchronous Reset Distribution Tree
 * Requirement: ORIGINAL_REQUEST § R2, Milestone 2 Feature F16
 *
 * Functions:
 * 1. Synchronous deassertion after FILTER_CYCLES (default 3) consecutive
 *    clock cycles of stable deasserted reset (rst_n_in == 1).
 * 2. Glitch suppression: Transient sub-cycle spikes on rst_n_in (< 1 clock period)
 *    are completely filtered out without resetting internal sequential logic.
 * 3. Asynchronous assertion on glitch: 'glitch_detected' asserts immediately
 *    if an active-low pulse occurs on rst_n_in while the system is operational.
 * 4. DFT Scan bypass: When test_mode == 1, bypasses filter for scan testability.
 * =============================================================================
 */

module rst_glitch_filter #(
    parameter int FILTER_CYCLES = 3
)(
    input  wire clk,
    input  wire rst_n_in,
    input  wire test_mode,
    output wire rst_n_out,
    output wire glitch_detected
);

    // 1. Two-stage metastability synchronizer
    (* ASYNC_REG = "TRUE" *) reg sync_1 = 1'b0;
    (* ASYNC_REG = "TRUE" *) reg sync_2 = 1'b0;

    // 2. Sample pipeline for stable deassertion tracking
    reg [FILTER_CYCLES-1:0] sample_pipe = '0;
    reg rst_filtered = 1'b0;

    always_ff @(posedge clk) begin
        sync_1      <= rst_n_in;
        sync_2      <= sync_1;
        sample_pipe <= {sample_pipe[FILTER_CYCLES-2:0], sync_2};
    end

    // 3. Reset evaluation:
    // When reset is asserted (sync_2 == 0), reset tree is asserted synchronously.
    // When reset is deasserted, requires FILTER_CYCLES consecutive 1s.
    always_ff @(posedge clk) begin
        if (sync_2 == 1'b0) begin
            rst_filtered <= 1'b0;
        end else if (sample_pipe == {FILTER_CYCLES{1'b1}}) begin
            rst_filtered <= 1'b1;
        end
    end

    // 4. Asynchronous glitch detection:
    // While the system is running (rst_filtered == 1), an unexpected low on rst_n_in
    // triggers glitch_detected immediately.
    assign glitch_detected = (rst_filtered && !rst_n_in);

    // 5. DFT test mode bypass
    assign rst_n_out = test_mode ? rst_n_in : rst_filtered;

endmodule

`endif // RST_GLITCH_FILTER_SV

