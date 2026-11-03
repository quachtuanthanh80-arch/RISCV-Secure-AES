`timescale 1ns/1ps

`ifndef RST_GLITCH_FILTER_SV
`define RST_GLITCH_FILTER_SV

module rst_glitch_filter #(
    parameter int FILTER_CYCLES = 3
)(
    input  wire clk,
    input  wire rst_n_in,
    input  wire test_mode,
    output wire rst_n_out,
    output wire glitch_detected
);
    (* ASYNC_REG = "TRUE" *) reg sync_1 = 1'b0;
    (* ASYNC_REG = "TRUE" *) reg sync_2 = 1'b0;

    reg [FILTER_CYCLES-1:0] sample_pipe = {FILTER_CYCLES{1'b0}};
    reg rst_filtered = 1'b0;

    always @(posedge clk) begin
        sync_1      <= rst_n_in;
        sync_2      <= sync_1;
        sample_pipe <= {sample_pipe[FILTER_CYCLES-2:0], sync_2};
    end

    always @(posedge clk) begin
        if (sync_1 == 1'b0) begin
            rst_filtered <= 1'b0;
        end else if (sample_pipe == {FILTER_CYCLES{1'b1}}) begin
            rst_filtered <= 1'b1;
        end
    end

    assign glitch_detected = (rst_filtered && !rst_n_in);
    assign rst_n_out = test_mode ? rst_n_in : rst_filtered;

endmodule

`endif

module top_module #(
    parameter bit ENABLE_SECURITY_DEFENSES = 1
)(
    input  wire        clk,
    input  wire        rst_n,
    output wire        irq
);
    // MMIO & Memory Interface Wires
    wire [31:0] mem_addr;
    wire        mem_write;
    wire [31:0] mem_wdata;
    wire        mem_valid;
    wire        mem_ready = 1'b1;
    wire [31:0] mem_rdata;

    // MAC interface
    wire               mac_start;
    wire signed [7:0]  mac_a;
    wire signed [7:0]  mac_b;
    wire signed [15:0] mac_c;

    // CPU debug signals
    wire        reg_write;
    wire [4:0]  rd_addr;
    wire [4:0]  rs1_addr;
    wire [4:0]  rs2_addr;
    wire [31:0] alu_out;
    wire [31:0] pc;
    wire        mem_read;
    wire [31:0] pc_next;

    // Hardware Reset Glitch Filter & Synchronous Reset Tree
    wire rst_n_glitch_out;
    wire rst_n_filtered = ENABLE_SECURITY_DEFENSES ? rst_n_glitch_out : rst_n;

    generate
        if (ENABLE_SECURITY_DEFENSES) begin : gen_glitch_filter
            rst_glitch_filter #(
                .FILTER_CYCLES(3)
            ) u_rst_glitch_filter (
                .clk             (clk),
                .rst_n_in        (rst_n),
                .test_mode       (1'b0),
                .rst_n_out       (rst_n_glitch_out),
                .glitch_detected ()
            );
        end else begin : gen_no_glitch_filter
            assign rst_n_glitch_out = rst_n;
        end
    endgenerate

    // MMIO register pipeline
    (* dont_touch = "true" *) reg signed  [7:0] mac_a_reg, mac_b_reg;
    (* dont_touch = "true" *) reg signed [15:0] mac_c_reg;
    (* dont_touch = "true" *) reg               mac_start_reg;

    reg [31:0] mem_addr_reg;
    reg        mem_write_reg;
    reg [31:0] mem_wdata_reg;
    reg        mem_valid_reg;

    always @(posedge clk or negedge rst_n_filtered) begin
        if (!rst_n_filtered) begin
            mem_addr_reg   <= 0;
            mem_write_reg  <= 0;
            mem_wdata_reg  <= 0;
            mem_valid_reg  <= 0;
        end else begin
            mem_addr_reg   <= mem_addr;
            mem_write_reg  <= mem_write;
            mem_wdata_reg  <= mem_wdata;
            mem_valid_reg  <= mem_valid;
        end
    end

    // Decode MMIO addresses and drive the MAC inputs
    always @(posedge clk or negedge rst_n_filtered) begin
        if (!rst_n_filtered) begin
            mac_a_reg   <= 0;
            mac_b_reg   <= 0;
            mac_c_reg   <= 0;
            mac_start_reg <= 0;
        end else begin
            // Default: no action
            mac_start_reg <= 0;

            if (mem_write_reg && mem_valid_reg) begin
                case (mem_addr_reg)
                    32'h8000_0000: mac_a_reg <= mem_wdata_reg[7:0];   // A
                    32'h8000_0004: mac_b_reg <= mem_wdata_reg[7:0];   // B
                    32'h8000_0008: mac_c_reg <= mem_wdata_reg[15:0];  // C (16-bit)
                    32'h8000_000C: mac_start_reg <= mem_wdata_reg[0]; // start pulse
                    default:       ;
                endcase
            end
        end
    end

    assign mac_start = mac_start_reg;
    assign mac_a     = mac_a_reg;
    assign mac_b     = mac_b_reg;
    assign mac_c     = mac_c_reg;

    (* dont_touch = "true" *) wire        mac_fault_int;
    (* dont_touch = "true" *) wire        mac_valid_int;
    (* dont_touch = "true" *) wire signed [15:0] mac_out_int;
    (* dont_touch = "true" *) wire        mac_rollback_int;

    generate
        if (ENABLE_SECURITY_DEFENSES) begin : gen_secure_mac
            (* dont_touch = "true" *)
            secure_mac #(.IN_WIDTH(8), .OUT_WIDTH(16), .USE_ADAPTIVE_THRESHOLD(1)) u_mac (
                .clk                   (clk),
                .rst_n                 (rst_n_filtered),
                .test_mode             (1'b0),
                .a                     (mac_a),
                .b                     (mac_b),
                .c                     (mac_c),
                .start                 (mac_start_reg),
                .context_reset         (1'b0),
                .alpha_sel             (1'b1),
                .cfg_anomaly_threshold (16'sd0),
                .out                   (mac_out_int),
                .fault_detected        (mac_fault_int),
                .valid                 (mac_valid_int),
                .rollback              (mac_rollback_int),
                .shadow_acc_corrupted  (),
                .ewma_mean_out         (),
                .ewma_mad_out          (),
                .active_threshold_out  ()
            );
            assign irq = mac_fault_int;
        end else begin : gen_baseline_mac
            (* dont_touch = "true" *)
            baseline_mac #(.IN_WIDTH(8), .OUT_WIDTH(16)) u_mac (
                .clk   (clk),
                .rst_n (rst_n_filtered),
                .a     (mac_a),
                .b     (mac_b),
                .c     (mac_c),
                .start (mac_start_reg),
                .out   (mac_out_int),
                .valid (mac_valid_int)
            );
            assign mac_fault_int    = 1'b0;
            assign mac_rollback_int = 1'b0;
            assign irq              = 1'b0;
        end
    endgenerate
    
    wire [31:0] dmem_rdata;
    dmem u_dmem (
        .clk   (clk),
        .we    (mem_write & mem_valid & (~mem_addr[31])),
        .wstrb (4'b1111),
        .a     (mem_addr),
        .wd    (mem_wdata),
        .rd    (dmem_rdata)
    );

    // Sticky MAC status flags for software polling
    reg mac_done_reg;
    reg mac_fault_sticky;

    always @(posedge clk or negedge rst_n_filtered) begin
        if (!rst_n_filtered) begin
            mac_done_reg     <= 1'b0;
            mac_fault_sticky <= 1'b0;
        end else begin
            if (mac_start_reg) begin
                mac_done_reg     <= 1'b0;
                mac_fault_sticky <= 1'b0;
            end else begin
                if (mac_valid_int) begin
                    mac_done_reg <= 1'b1;
                end
                if (mac_fault_int) begin
                    mac_fault_sticky <= 1'b1;
                end
            end
        end
    end

    // MMIO Read Decoding
    reg [31:0] mmio_rdata;
    always @(*) begin
        case (mem_addr)
            32'h8000_0008: mmio_rdata = {16'b0, mac_out_int};
            32'h8000_0014: mmio_rdata = {30'b0, (mac_done_reg | mac_valid_int), (mac_fault_sticky | mac_fault_int)};
            default:       mmio_rdata = 32'b0;
        endcase
    end
    assign mem_rdata = mem_addr[31] ? mmio_rdata : dmem_rdata;

    (* dont_touch = "true" *)
    riscv_cpu u_cpu (
        .clk            (clk),
        .rst_n          (rst_n_filtered),

        .mem_addr       (mem_addr),
        .mem_write      (mem_write),
        .mem_wdata      (mem_wdata),
        .mem_valid      (mem_valid),
        .mem_ready      (mem_ready),
        .mem_rdata      (mem_rdata),

        .mac_start      (),
        .mac_a          (),
        .mac_b          (),
        .mac_c          (),
        .mac_out        (mac_out_int),
        .mac_fault      (mac_fault_int),
        .mac_valid      (mac_valid_int),
        .mac_rollback   (mac_rollback_int),

        .irq            (irq),

        .reg_write      (reg_write),
        .rd_addr        (rd_addr),
        .rs1_addr       (rs1_addr),
        .rs2_addr       (rs2_addr),
        .alu_out        (alu_out),
        .pc             (pc),
        .mem_read       (mem_read),
        .pc_next        (pc_next)
    );

endmodule