`timescale 1ns/1ps

`ifndef SVA_FAIL
`define SVA_FAIL(msg) $fatal(1, "SVA-FAIL %s", msg)
`endif

module secure_mac_sva #(
    parameter OUT_WIDTH = 32
)(
    input logic clk,
    input logic rst_n,
    input logic valid,
    input logic fault_detected,
    input logic rollback,
    input logic signed [OUT_WIDTH-1:0] out,
    input logic signed [OUT_WIDTH-1:0] shadow_acc
);

    logic rst_n_d;
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n)
            rst_n_d <= 1'b0;
        else
            rst_n_d <= 1'b1;
    end

    // SVA 1: Rollback & Output Recovery Invariant
    // When rollback is asserted, fault_detected must be high and output matches shadow accumulator.
    // When fault_detected is asserted without rollback (checkpoint corrupted), output must be clamped to 0.
    always @(posedge clk) begin
        if (rst_n) begin
            if (rollback) begin
                if (!fault_detected) begin
                    `SVA_FAIL("[SVA-MAC FAIL] Rollback asserted without fault_detected!");
                end
                if (out !== shadow_acc) begin
                    `SVA_FAIL("[SVA-MAC FAIL] Rollback asserted but output does not match shadow accumulator!");
                end
            end else if (fault_detected) begin
                if (out !== '0) begin
                    `SVA_FAIL("[SVA-MAC FAIL] Fault detected with corrupted checkpoint did not clamp output to zero!");
                end
            end
        end
    end

    // SVA 2: Reset Clear Invariant (Synchronous check when reset is asserted)
    always @(posedge clk) begin
        if (!rst_n && !rst_n_d && $time > 0) begin
            if (fault_detected !== 1'b0) begin
                `SVA_FAIL("[SVA-MAC FAIL] fault_detected not 0 during reset!");
            end
            if (rollback !== 1'b0) begin
                `SVA_FAIL("[SVA-MAC FAIL] rollback not 0 during reset!");
            end
            if (valid !== 1'b0) begin
                `SVA_FAIL("[SVA-MAC FAIL] valid not 0 during reset!");
            end
        end
    end

    // SVA 3: Output Stability and Unknown Prevention
    always @(posedge clk) begin
        if (rst_n && valid && !fault_detected) begin
            if ($isunknown(out)) begin
                `SVA_FAIL("[SVA-MAC FAIL] 'out' has X/Z bits while valid is asserted!");
            end
        end
    end

endmodule
