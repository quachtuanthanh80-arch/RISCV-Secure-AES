`timescale 1ns/1ps

`ifndef SVA_FAIL
`define SVA_FAIL(msg) $fatal(1, "SVA-FAIL %s", msg)
`endif

module ewma_tracker_sva #(
    parameter int WIDTH = 32,
    parameter int WARMUP_SAMPLES = 16,
    parameter signed [WIDTH-1:0] MIN_THRESHOLD_FLOOR = 32'sd2000
)(
    input  logic                     clk,
    input  logic                     rst_n,
    input  logic                     context_reset,
    input  logic                     valid_in,
    input  logic                     warmup_done,
    input  logic signed [WIDTH-1:0]  threshold_out,
    input  logic signed [WIDTH-1:0]  mean_out,
    input  logic signed [WIDTH-1:0]  mad_out
);

    logic prev_warmup_done;
    logic prev_context_reset;

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            prev_warmup_done   <= 1'b0;
            prev_context_reset <= 1'b0;
        end else begin
            prev_warmup_done   <= warmup_done;
            prev_context_reset <= context_reset;
        end
    end

    logic rst_n_d;
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n)
            rst_n_d <= 1'b0;
        else
            rst_n_d <= 1'b1;
    end

    // 1. Reset Property: Reset must clear warmup state (Synchronous check when reset is asserted)
    always @(posedge clk) begin
        if (!rst_n && !rst_n_d && $time > 0) begin
            if (warmup_done) begin
                `SVA_FAIL("[SVA FAIL] EWMA reset did not clear warmup_done!");
            end
        end
    end

    // 2. Context Reset Property: A context_reset pulse must clear warmup_done on next cycle
    always @(posedge clk) begin
        if (rst_n && prev_context_reset) begin
            if (warmup_done) begin
                `SVA_FAIL("[SVA FAIL] EWMA context_reset did not clear warmup_done!");
            end
        end
    end

    // 3. Floor Clamping Property: When warmup is completed, threshold must not be below floor
    always @(posedge clk) begin
        if (rst_n && warmup_done && !$isunknown(threshold_out)) begin
            if (threshold_out < MIN_THRESHOLD_FLOOR) begin
                `SVA_FAIL("[SVA FAIL] EWMA threshold violated MIN_THRESHOLD_FLOOR!");
            end
        end
    end

    // 4. Warmup Monotonicity Property: warmup_done stays high until reset or context_reset
    always @(posedge clk) begin
        if (rst_n && !context_reset && !prev_context_reset && prev_warmup_done) begin
            if (!warmup_done) begin
                `SVA_FAIL("[SVA FAIL] EWMA warmup_done de-asserted without reset or context_reset!");
            end
        end
    end

endmodule
